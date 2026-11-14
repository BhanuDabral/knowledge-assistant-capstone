"""src/ingest/pipeline.py — the W8 ingestion pipeline for the capstone corpus (Topic 5).

    parse (PyMuPDF + headings) → scanned-PDF check → chunk (heading-aware) → scrub PII
    → enrich (metadata schema) → embed → RagIndex  (→ Qdrant via scripts/ingest_corpus.py)

The Growth Guide's version dispatches by extension and writes straight to Qdrant. Here:
  • The corpus is PDFs only (measured in W8), so there is one parser; .md/.txt fall back to
    one "page" each, as in W6/W7. HTML/DOCX parsing is covered in the W8 notebooks.
  • Chunks keep page_start/page_end (the guide sets page = None), so the page-hit KPI
    measured since W6 still works.
  • The result is the same RagIndex as W6/W7 (vectors + chunk dicts + meta), so save_index,
    upsert_index (Qdrant) and the eval need no new code paths. Every chunk dict IS the
    payload: the guide's "payload = the whole chunk" advice holds already.
  • Document metadata (publisher, date, version) comes from data/corpus/metadata.json,
    copied from SOURCES.md, not from the ingestion date (the guide's placeholder).

Metadata on every chunk: the W8 9-field schema (chunk_id, source, doc_type, section_path,
page, date, language, version, ingested_at) plus page_start/page_end (W6), title, publisher,
year (an int, for range filters), has_pii / pii_types / pii_flags_count, and the build settings.
"""
from __future__ import annotations

import collections
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from src.ingest.chunkers import INGEST_CHUNKERS, chunk_parsed
from src.ingest.parsers import ParsedPdf, check_parsed, parse_pdf
from src.ingest.pii import SPACY_MODEL, get_analyzer, scrub_pii
from src.pipeline.settings import Settings
from src.rag.naive_rag import DEFAULT_EXCLUDE, EMBED_MODEL, RagIndex, embed_texts, read_pages

logger = logging.getLogger(__name__)

DOC_META_PATH = Path("data/corpus/metadata.json")
SUFFIXES = (".pdf", ".md", ".txt")
SCRUBBER = f"regex+presidio({SPACY_MODEL})"


@dataclass
class IngestReport:
    files: dict = field(default_factory=dict)          # name -> {chunks, headings, pii_flags} or {skipped}
    flags: list[dict] = field(default_factory=list)    # every PII flag, with its chunk id (stays local)
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> dict:
        by_type = collections.Counter(f["type"] for f in self.flags)
        by_leg = collections.Counter(f["leg"] for f in self.flags)
        return {"files": len([f for f in self.files.values() if "skipped" not in f]),
                "skipped": [n for n, f in self.files.items() if "skipped" in f],
                "chunks": sum(f.get("chunks", 0) for f in self.files.values()),
                "chunks_with_pii": len({f["chunk_id"] for f in self.flags}),
                "pii_flags": len(self.flags), "by_type": dict(by_type), "by_leg": dict(by_leg)}


def load_doc_meta(path: str | Path = DOC_META_PATH) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    data.pop("_about", None)
    return data


def parse_file(path: Path) -> ParsedPdf:
    """PDF → pages + headings; .md/.txt → one page, no headings."""
    if path.suffix.lower() == ".pdf":
        return parse_pdf(path)
    return ParsedPdf(read_pages(path), [], 0.0)


def enrich(chunk: dict, doc: dict, ingested_at: str, scrubbed: str, flags: list[dict]) -> dict:
    """Attach the metadata schema to one chunk (its text replaced by the scrubbed text)."""
    return {
        **chunk,
        "text": scrubbed,
        "doc_type": Path(chunk["source"]).suffix.lstrip(".").lower(),
        "page": chunk["page_start"],
        "title": doc.get("title", Path(chunk["source"]).stem),
        "publisher": doc.get("publisher", "unknown"),
        "date": doc.get("date"), "year": doc.get("year"), "version": doc.get("version"),
        "language": "en",
        "ingested_at": ingested_at,
        "has_pii": bool(flags), "pii_types": sorted({f["type"] for f in flags}),
        "pii_flags_count": len(flags),
    }


def chunk_corpus(corpus_dir: str | Path, chunker: str = "heading", exclude: frozenset[str] = DEFAULT_EXCLUDE,
                 scrub: bool = True, doc_meta: dict | None = None) -> tuple[list[dict], IngestReport]:
    """Everything before embedding: parse, check, chunk, scrub, enrich. No API calls."""
    if chunker not in INGEST_CHUNKERS:
        raise ValueError(f"chunker must be one of {INGEST_CHUNKERS}, got {chunker!r}")
    doc_meta = load_doc_meta() if doc_meta is None else doc_meta
    analyzer = get_analyzer() if scrub else None
    ingested_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    report, out = IngestReport(), []
    for path in sorted(Path(corpus_dir).iterdir()):
        if path.suffix.lower() not in SUFFIXES or path.name in exclude:
            continue
        try:
            parsed = parse_file(path)
        except Exception as exc:                                  # one bad file must not stop the run
            report.files[path.name] = {"skipped": f"parse failed: {exc}"}
            report.warnings.append(f"{path.name}: parse failed: {exc}")
            continue
        if warning := check_parsed(path.name, parsed):           # the scanned-PDF trap
            report.files[path.name] = {"skipped": warning}
            report.warnings.append(warning)
            continue
        doc = doc_meta.get(path.name, {})
        if not doc:
            report.warnings.append(f"{path.name}: no entry in metadata.json; publisher/date unknown")
        n_flags = 0
        chunks = chunk_parsed(path.name, parsed, chunker, title=doc.get("title", path.stem))
        for chunk in chunks:
            result = scrub_pii(chunk["text"], analyzer=analyzer) if scrub else None
            flags = result.flags if result else []
            report.flags += [{**f, "chunk_id": chunk["chunk_id"]} for f in flags]
            n_flags += len(flags)
            out.append(enrich(chunk, doc, ingested_at, result.text if result else chunk["text"], flags))
        report.files[path.name] = {"chunks": len(chunks), "headings": len(parsed.headings), "pii_flags": n_flags}
    return out, report


async def ingest_corpus(corpus_dir: str | Path, settings: Settings, chunker: str = "heading",
                        exclude: frozenset[str] = DEFAULT_EXCLUDE, scrub: bool = True,
                        model: str = EMBED_MODEL, size: int = 500) -> tuple[RagIndex, IngestReport]:
    """The whole pipeline: chunk_corpus, then embed the scrubbed text. Returns (index, report)."""
    t0 = time.perf_counter()
    chunks, report = chunk_corpus(corpus_dir, chunker, exclude, scrub)
    if not chunks:
        raise ValueError(f"no chunks from {corpus_dir}: {report.warnings}")
    vectors, cost = await embed_texts([c["text"] for c in chunks], settings, model)
    meta = {
        "embedder": "fake" if settings.use_fake else model, "dim": int(vectors.shape[1]),
        "chunker": chunker, "chunk_size": size, "chunk_overlap": 0,
        "scrubber": SCRUBBER if scrub else "none", "parser": "pymupdf+headings",
        "n_chunks": len(chunks), "documents": sorted({c["source"] for c in chunks}), "excluded": sorted(exclude),
        "pii": report.summary(), "embed_cost_usd": round(cost, 6),
        "build_seconds": round(time.perf_counter() - t0, 1),
    }
    return RagIndex(vectors, chunks, meta), report
