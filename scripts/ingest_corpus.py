"""scripts/ingest_corpus.py — run the W8 ingestion pipeline over the capstone corpus.

    python scripts/ingest_corpus.py --chunker heading --out data/index/v2-heading
    python scripts/ingest_corpus.py --chunker heading --out data/index/v2-heading --collection capstone_chunks_v2
    python scripts/ingest_corpus.py --chunker sentence-meta --dry-run      # parse+chunk+scrub only, $0

Writes the NumPy index (<out>.npy/.json, git-ignored, as W6/W7) and <out>.pii.json: every PII flag
with its chunk id and the matched text. That file stays local (data/index/ is git-ignored); the
committed audit (docs/wk8-pii-audit.md) reports counts and types, not the matched values.
With --collection, the index is also upserted to Qdrant, with payload indexes for filtering
(no re-embedding: the same vectors).

Needs: pip install -r requirements-ingest.txt && python -m spacy download en_core_web_sm
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

from src.ingest.chunkers import INGEST_CHUNKERS  # noqa: E402
from src.ingest.pipeline import chunk_corpus, ingest_corpus  # noqa: E402
from src.pipeline.settings import Settings  # noqa: E402
from src.rag.naive_rag import save_index  # noqa: E402


def print_report(report) -> None:
    for name, f in report.files.items():
        if "skipped" in f:
            print(f"  ✗ {name}: {f['skipped']}")
        else:
            print(f"  ✓ {name}: {f['chunks']} chunks, {f['headings']} headings, {f['pii_flags']} PII flags")
    for w in report.warnings:
        print(f"  ⚠ {w}")
    s = report.summary()
    print(f"\n══ Summary ══\nFiles ingested: {s['files']} (skipped: {len(s['skipped'])})\n"
          f"Total chunks:   {s['chunks']}\nChunks w/ PII:  {s['chunks_with_pii']}\n"
          f"PII flags:      {s['pii_flags']}  by type {s['by_type']}  by leg {s['by_leg']}")


async def main(args) -> int:
    load_dotenv(".env")
    if args.dry_run:
        _, report = chunk_corpus(args.corpus, args.chunker, scrub=not args.no_scrub)
        print_report(report)
        return 0
    settings = Settings()
    index, report = await ingest_corpus(args.corpus, settings, args.chunker, scrub=not args.no_scrub)
    print_report(report)
    npy, js = save_index(index, args.out)
    Path(args.out).with_suffix(".pii.json").write_text(json.dumps(report.flags, ensure_ascii=False, indent=1),
                                                       encoding="utf-8")
    print(f"\nSaved {npy} + {js} (+ .pii.json)  embed cost ${index.meta['embed_cost_usd']:.4f}  "
          f"{index.meta['build_seconds']} s")
    if args.collection:
        from src.rag.qdrant_store import PAYLOAD_INDEXES, upsert_index
        q = upsert_index(index, args.collection, recreate=args.recreate)
        print(f"Upserted {len(q)} points to Qdrant collection {args.collection!r} "
              f"(payload indexes: {', '.join(f for f in PAYLOAD_INDEXES if f in index.chunks[0])})")
    return 0


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--corpus", default="data/corpus/raw")
    p.add_argument("--chunker", choices=INGEST_CHUNKERS, default="heading")
    p.add_argument("--out", default="data/index/v2-heading", help="path prefix for the NumPy index")
    p.add_argument("--collection", help="also upsert to this Qdrant collection (e.g. capstone_chunks_v2)")
    p.add_argument("--recreate", action="store_true", help="drop and recreate the collection first")
    p.add_argument("--no-scrub", action="store_true", help="skip PII scrubbing (for comparison only)")
    p.add_argument("--dry-run", action="store_true", help="parse, chunk and scrub only: no embedding, $0")
    return p.parse_args(argv)


if __name__ == "__main__":
    sys.exit(asyncio.run(main(parse_args())))
