"""scripts/cache_admin.py — W10: inspect and operate the semantic cache (the runbooks' commands).

    python -m scripts.cache_admin stats                         # entries, hits, oldest / newest entry
    python -m scripts.cache_admin entries --like "FSM-N05"      # cached questions matching a text, with times
    python -m scripts.cache_admin ask "What does MAS Notice FSM-N05 require?"            # through the cache
    python -m scripts.cache_admin ask "What does MAS Notice FSM-N05 require?" --no-cache # live KB only
    python -m scripts.cache_admin ask "What does MAS Notice FSM-N05 require?" --stream   # as the UI (/ask) asks
    python -m scripts.cache_admin clear                         # empty the cache (the table stays)

`ask` runs rag_answer, the /ask_batched path: it reads and writes the `answer` entries. The UI calls /ask,
which uses `stream` entries: check those with `ask --stream` (rag_stream_answer, the same cache logic).
`entries` and `clear` cover both kinds. The database is the app's (PIPELINE_CACHE_DB, default
data/cache.db) unless --db is given. Times are local.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402


def _when(ts: float | None) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") if ts else "—"


async def ask(question: str, use_cache: bool, settings, stream: bool = False) -> None:
    from src.rag.naive_rag import rag_answer, rag_stream_answer
    from src.rag.qdrant_store import open_index
    if settings.rag_index is None:
        raise SystemExit("PIPELINE_RAG_INDEX is not set: retrieval (and so the cache) is off")
    index = open_index(str(settings.rag_index))
    fn = rag_stream_answer if stream else rag_answer
    r = await fn(question, index, settings, settings.rag_k, use_cache=use_cache)
    print(f"path:             {'/ask (UI, stream entries)' if stream else '/ask_batched (answer entries)'}")
    print(f"cache_hit:        {r.cache_hit}" + ("" if use_cache else "   (cache bypassed: live KB)"))
    if r.cache_hit:
        print(f"cache_similarity: {r.cache_similarity}")
        print(f"matched_question: {r.cache_matched!r}")
    print(f"latency:          {r.latency_s * 1000:.0f} ms   cost: ${r.answer.cost_usd:.6f}")
    print(f"sources:          {', '.join(r.answer.sources) or '—'}")
    print(f"answer:           {r.answer.content}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--db", help="cache database (default: PIPELINE_CACHE_DB or data/cache.db)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stats")
    e = sub.add_parser("entries")
    e.add_argument("--like", help="only questions containing this text")
    sub.add_parser("clear")
    a = sub.add_parser("ask")
    a.add_argument("question")
    a.add_argument("--no-cache", action="store_true", help="bypass the cache: answer from the live KB")
    a.add_argument("--stream", action="store_true", help="the UI's path (/ask): stream entries")
    args = p.parse_args(argv)

    load_dotenv(".env")
    from src.pipeline.settings import Settings
    from src.rag import cache
    settings = Settings()
    if args.db:
        settings = settings.model_copy(update={"cache_db": Path(args.db)})
    db = settings.cache_db

    if args.cmd == "stats":
        s = cache.stats(db)
        print(f"db {db} · threshold {settings.cache_threshold} · identifier guard "
              f"{'on' if settings.cache_guard else 'off'} · cache {'on' if settings.cache_enabled else 'OFF'}")
        print(f"entries {s['n_entries']} {s['by_kind']} · hits {s['total_hits']} · "
              f"oldest {_when(s['oldest_created_ts'])} · newest {_when(s['newest_created_ts'])}")
    elif args.cmd == "entries":
        rows = cache.entries(db, like=args.like)
        print(f"{len(rows)} entr{'y' if len(rows) == 1 else 'ies'}" + (f" matching {args.like!r}" if args.like else ""))
        for r in rows:
            print(f"  created {_when(r['created_ts'])}  hits {r['hit_count']:>3}  last hit {_when(r['last_hit_ts'])}"
                  f"  [{r['kind']}]  {r['question'][:90]}")
    elif args.cmd == "clear":
        print(f"cleared {cache.clear(db)} entries from {db}")
    else:
        asyncio.run(ask(args.question, not args.no_cache, settings, args.stream))
    return 0


if __name__ == "__main__":
    sys.exit(main())
