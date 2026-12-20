"""scripts/update_document.py — W10: add, replace or retire ONE document in the live Qdrant collection.

    python -m scripts.update_document "data/corpus/raw/MAS Notice FSM-N05.pdf"              # replace (or add)
    python -m scripts.update_document "data/corpus/raw/MAS Notice FSM-N05.pdf" --dry-run    # what would change, $0
    python -m scripts.update_document "MAS Notice FSM-N05.pdf" --remove                     # retire a document
    python -m scripts.update_document "<file>" --keep-cache    # batch updates only: run cache.clear() after the last
    python -m scripts.update_document "MAS Notice FSM-N05.pdf" --history                    # versions + tombstone times
    python -m scripts.update_document "MAS Notice FSM-N05.pdf" --restore 1796000000.123     # roll back to a version

What it does (docs/runbooks/document_update.md):
    1. parse → chunk (the collection's own chunker) → scrub PII → embed the new version
    2. insert the new chunks (live); all or nothing
    3. tombstone the chunks that were live before (payload deleted_at; points kept, reversible)
    4. clear the semantic cache (data/cache.db), even if a step failed: DEFAULT. --keep-cache is the exception
       Insert-then-tombstone: the document always has a live version (DR #2, ADR 0001 §19)
    5. append a row to docs/kb-changelog.md (date, file, counts, kb_version)

M2 names (scripts/kb_add.py, kb_update.py, kb_delete.py) run this script with --only add, --only update
or --remove: add refuses a document that is already live, update refuses one that isn't.

The collection is the app's: PIPELINE_RAG_INDEX=qdrant:<name> from .env, or --collection.
A running API sees the change at once in dense mode (the live filter runs in Qdrant); in a BM25 /
hybrid mode, restart it so its in-memory BM25 index is rebuilt without the old chunks.
Needs the W8 ingest dependencies: pip install -r requirements-ingest.txt
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

CHANGELOG = Path("docs/kb-changelog.md")
CHANGELOG_HEAD = """# KB changelog

One row per document update, appended by `scripts/update_document.py` (W10). Tombstoned chunks stay in Qdrant
with a `deleted_at` timestamp; see `docs/runbooks/document_update.md` to roll an update back.

| When (local) | Collection | Document | Action | Tombstoned | Inserted | Cache cleared | kb_version |
|---|---|---|---|---|---|---|---|
"""


def log_change(collection: str, result: dict, action: str, path: Path = CHANGELOG) -> None:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(CHANGELOG_HEAD, encoding="utf-8")
    cleared = result["cache_cleared"] if result.get("cache_cleared_flag", True) else "NO (--keep-cache)"
    row = (f"| {datetime.now():%Y-%m-%d %H:%M} | {collection} | {result['source']} | {action} | "
           f"{result['tombstoned']} | {result['ingested']} | {cleared} | {result.get('kb_version', '—')} |\n")
    with path.open("a", encoding="utf-8") as f:
        f.write(row)


def only_check(only: str | None, source: str, live: int) -> str | None:
    """--only add / --only update (the M2 kb_add / kb_update scripts): an error message, or None to go on."""
    if only == "add" and live:
        return f"{source} already has {live} live chunks: use scripts/kb_update.py to replace it"
    if only == "update" and not live:
        return f"{source} has no live chunks: use scripts/kb_add.py to add it"
    return None


def collection_from(args) -> str:
    if args.collection:
        return args.collection
    spec = os.environ.get("PIPELINE_RAG_INDEX", "").strip()
    from src.rag.qdrant_store import QDRANT_PREFIX
    if not spec.startswith(QDRANT_PREFIX):
        raise SystemExit("No Qdrant collection: set PIPELINE_RAG_INDEX=qdrant:<name> in .env or pass --collection")
    return spec[len(QDRANT_PREFIX):]


async def main(args) -> int:
    load_dotenv(".env")
    from src.ingest.pipeline import ingest_or_update_source, prepare_source, remove_source
    from src.pipeline.settings import Settings
    from src.rag import cache
    from src.rag.qdrant_store import QdrantIndex, restore_version, source_history

    settings = Settings()
    collection = collection_from(args)
    index = QdrantIndex.connect(collection)
    path = Path(args.document)
    source = path.name
    print(f"Collection {collection!r}: {index.count()} live chunks, {index.count(live_only=False)} points")
    print(f"Document   {source!r}: {index.count(source)} live chunks now")

    if args.history:
        print("\nVersions (tombstoned oldest first, then live):")
        for v in source_history(index.client, collection, source):
            when = "LIVE" if v["deleted_at"] is None else \
                f"tombstoned {datetime.fromtimestamp(v['deleted_at']):%Y-%m-%d %H:%M:%S}  --restore {v['deleted_at']}"
            print(f"  {v['chunks']:>5} chunks  {when}")
        return 0

    if args.restore is not None:
        retired, restored = restore_version(index.client, collection, source, args.restore)
        n_cleared = 0 if args.keep_cache else cache.clear(settings.cache_db)
        result = {"source": source, "tombstoned": retired, "ingested": restored, "cache_cleared": n_cleared,
                  "cache_cleared_flag": not args.keep_cache}
        log_change(collection, result, f"restore {args.restore}")
        print(f"\nRolled back {source}: retired {retired} live chunks, restored {restored}; "
              f"cache cleared: {n_cleared if not args.keep_cache else 'NO (--keep-cache)'}. Logged in {CHANGELOG}")
        return 0

    if not args.remove and (problem := only_check(args.only, source, index.count(source))):
        raise SystemExit(problem)

    if args.dry_run:
        if args.remove:
            print(f"Dry run: --remove would tombstone {index.count(source)} chunks and insert none.")
            return 0
        chunks, report = prepare_source(path, index, scrub=not args.no_scrub)
        print(f"Dry run: would tombstone {index.count(source)} chunks and insert {len(chunks)} "
              f"({report.files.get(source, {})}); cache {'kept' if args.keep_cache else 'cleared'}. Nothing written.")
        for w in report.warnings:
            print(f"  ⚠ {w}")
        return 0

    if args.remove:
        result = remove_source(source, index, settings, clear_cache_after=not args.keep_cache)
        action = "remove"
    else:
        result = await ingest_or_update_source(path, index, settings, scrub=not args.no_scrub,
                                               clear_cache_after=not args.keep_cache)
        action = "add" if result["tombstoned"] == 0 else "replace"
    result["cache_cleared_flag"] = not args.keep_cache
    log_change(collection, result, action)

    print(f"\nUpdate complete for {source} ({action}):")
    print(f"  Tombstoned:    {result['tombstoned']} old chunks (kept, deleted_at set)")
    print(f"  Inserted:      {result['ingested']} new chunks" + (
        f"  ({result['pii_flags']} PII flags, embed ${result['embed_cost_usd']:.5f}, {result['seconds']} s)"
        if action != "remove" else ""))
    if args.keep_cache:
        print("  Cache cleared: NO (--keep-cache). Cached answers may now be STALE: after the last update run")
        print("                 python -m scripts.cache_admin clear")
    else:
        print(f"  Cache cleared: {result['cache_cleared']} entries")
    print(f"  Now live:      {index.count(source)} chunks of this document; logged in {CHANGELOG}")
    return 0


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("document", help="path to the new version (or, with --remove, the file name)")
    p.add_argument("--collection", help="Qdrant collection (default: from PIPELINE_RAG_INDEX)")
    p.add_argument("--remove", action="store_true", help="retire the document: tombstone only")
    p.add_argument("--only", choices=("add", "update"),
                   help="add: refuse if the document is already live; update: refuse if it isn't (M2 kb_* scripts)")
    p.add_argument("--keep-cache", action="store_true",
                   help="do NOT clear the semantic cache (batch updates only; clear once at the end)")
    p.add_argument("--no-scrub", action="store_true", help="skip PII scrubbing (comparison runs only)")
    p.add_argument("--dry-run", action="store_true", help="parse and count only: no embedding, no writes")
    p.add_argument("--history", action="store_true", help="list the document's versions (tombstone times)")
    p.add_argument("--restore", type=float, metavar="DELETED_AT",
                   help="roll back to the version tombstoned at this time (from --history)")
    return p.parse_args(argv)


if __name__ == "__main__":
    sys.exit(asyncio.run(main(parse_args())))
