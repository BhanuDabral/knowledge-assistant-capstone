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

W10 — one document at a time (ingest_or_update_source, scripts/update_document.py):
    parse → chunk → scrub → enrich → embed → TOMBSTONE the live old chunks → insert new → clear the cache
Embedding comes before the tombstone, so the document is without live chunks only for the one
upsert call. Every new chunk also carries kb_version.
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
KB_VERSION = "2026-Q4"          # W10: YYYY-Q<N>; bump on a re-index or large corpus change (runbook step 4)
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
        "kb_version": KB_VERSION,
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
        out += chunk_file(path, chunker, analyzer, doc_meta, ingested_at, report, scrub)
    return out, report


def chunk_file(path: Path, chunker: str, analyzer, doc_meta: dict, ingested_at: str, report: IngestReport,
               scrub: bool = True) -> list[dict]:
    """One file through parse, check, chunk, scrub, enrich. [] (and a warning in report) if it's skipped."""
    try:
        parsed = parse_file(path)
    except Exception as exc:                                      # one bad file must not stop the run
        report.files[path.name] = {"skipped": f"parse failed: {exc}"}
        report.warnings.append(f"{path.name}: parse failed: {exc}")
        return []
    if warning := check_parsed(path.name, parsed):               # the scanned-PDF trap
        report.files[path.name] = {"skipped": warning}
        report.warnings.append(warning)
        return []
    doc = doc_meta.get(path.name, {})
    if not doc:
        report.warnings.append(f"{path.name}: no entry in metadata.json; publisher/date unknown")
    out, n_flags = [], 0
    chunks = chunk_parsed(path.name, parsed, chunker, title=doc.get("title", path.stem))
    for chunk in chunks:
        result = scrub_pii(chunk["text"], analyzer=analyzer) if scrub else None
        flags = result.flags if result else []
        report.flags += [{**f, "chunk_id": chunk["chunk_id"]} for f in flags]
        n_flags += len(flags)
        out.append(enrich(chunk, doc, ingested_at, result.text if result else chunk["text"], flags))
    report.files[path.name] = {"chunks": len(chunks), "headings": len(parsed.headings), "pii_flags": n_flags}
    return out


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


# ─── W10: update one document in a live Qdrant collection ───────────────────

def _update_chunker(index) -> str:
    """Re-chunk with the collection's own chunker, so updated and untouched documents stay comparable."""
    chunker = index.meta.get("chunker")
    return chunker if chunker in INGEST_CHUNKERS else "heading"


def prepare_source(path: str | Path, index, scrub: bool = True,
                   doc_meta: dict | None = None) -> tuple[list[dict], IngestReport]:
    """Parse, chunk, scrub and enrich one document the way `index` was built. No API calls, no writes."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    if path.suffix.lower() not in SUFFIXES:
        raise ValueError(f"{path.name}: only {SUFFIXES} are ingested")
    if path.name in DEFAULT_EXCLUDE:
        raise ValueError(f"{path.name} is excluded from the KB (superseded; see data/corpus/SOURCES.md)")
    report = IngestReport()
    ingested_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    chunks = chunk_file(path, _update_chunker(index), get_analyzer() if scrub else None,
                        load_doc_meta() if doc_meta is None else doc_meta, ingested_at, report, scrub)
    return chunks, report


async def ingest_or_update_source(path: str | Path, index, settings: Settings, scrub: bool = True,
                                  clear_cache_after: bool = True, doc_meta: dict | None = None) -> dict:
    """Add or replace one document in a Qdrant collection (an open QdrantIndex).

    1. prepare + embed the new version (before touching the collection)
    2. note the ids of the document's live chunks (the version being replaced)
    3. insert the new chunks (fresh UUID ids, no deleted_at → live); all or nothing
    4. tombstone exactly the ids from step 2 (points kept)
    5. clear the semantic cache, in a finally: it runs even when a step fails. clear_cache_after=False
       only for a batch of updates followed by ONE cache.clear() (docs/runbooks/document_update.md).
    Insert-then-tombstone (DR #2, ADR 0001 §19): the document always has a live version. If the insert
    fails, nothing was tombstoned and the old version stays live. For the one call between steps 3 and 4,
    both versions are live (a query may see old and new chunks together); if step 4 fails, both stay live
    until the update is re-run, and the error says so.
    Returns {source, tombstoned, ingested, cache_cleared, pii_flags, embed_cost_usd, seconds, kb_version}.
    """
    from src.rag import cache
    from src.rag import qdrant_store as qs
    t0 = time.perf_counter()
    chunks, report = prepare_source(path, index, scrub, doc_meta)
    if not chunks:
        raise ValueError(f"no chunks from {Path(path).name}: {report.warnings}")
    model = index.meta.get("embedder") or EMBED_MODEL
    vectors, cost = await embed_texts([c["text"] for c in chunks], settings,
                                      EMBED_MODEL if model == "fake" else model)
    source = Path(path).name
    build = {k: index.meta[k] for k in ("embedder", "chunker", "chunk_size", "chunk_overlap", "scrubber", "parser")
             if index.meta.get(k) is not None}
    build.setdefault("embedder", "fake" if settings.use_fake else model)     # an empty collection records none
    build.setdefault("chunker", _update_chunker(index))
    old_ids = qs.live_ids(index.client, index.collection, source)
    n_cleared = 0
    try:
        qs.upsert_chunks(index.client, index.collection, chunks, vectors, build)
        try:
            n_tombstoned = qs.tombstone_points(index.client, index.collection, old_ids)
        except Exception as e:
            raise RuntimeError(f"{source}: new version inserted but the old one could not be tombstoned, so both "
                               f"are live; re-run the update ({e})") from e
    finally:
        index.__dict__.pop("_bm25", None)               # W9 BM25 (this process) rebuilds on next use
        if clear_cache_after:
            n_cleared = cache.clear(settings.cache_db)
    return {"source": source, "tombstoned": n_tombstoned, "ingested": len(chunks), "cache_cleared": n_cleared,
            "pii_flags": len(report.flags), "embed_cost_usd": round(cost, 6),
            "seconds": round(time.perf_counter() - t0, 1), "kb_version": KB_VERSION}


def remove_source(source: str, index, settings: Settings, clear_cache_after: bool = True) -> dict:
    """Retire a document: tombstone its live chunks, insert nothing, clear the cache."""
    from src.rag import cache
    from src.rag.qdrant_store import tombstone_source
    n_cleared = 0
    try:
        n_tombstoned = tombstone_source(index.client, index.collection, source)
    finally:
        index.__dict__.pop("_bm25", None)
        if clear_cache_after:
            n_cleared = cache.clear(settings.cache_db)
    return {"source": source, "tombstoned": n_tombstoned, "ingested": 0, "cache_cleared": n_cleared}
