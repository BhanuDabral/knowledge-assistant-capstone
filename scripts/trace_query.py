"""scripts/trace_query.py — W12: trace one question through the capstone's real pipeline.

    python scripts/trace_query.py --golden g011                 # a golden question: relevant chunks marked
    python scripts/trace_query.py --golden g011 --k 10          # the same, with a deeper retrieval
    python scripts/trace_query.py "What does MAS Notice FSM-N05 require?"
    python scripts/trace_query.py --golden g011 --use-cache     # through the semantic cache, as the app
    python scripts/trace_query.py --golden g011 --json t.json   # the trace as JSON too

Stages: embed → cache → retrieve → rerank → prompt → generate (src/debug/live_trace.py). For a golden
question each retrieved chunk is marked relevant (expected document AND page) and the page hit@k shown:
the evidence for the W12 workflow's ISOLATE step (docs/runbooks/rag_debugging.md). Cost ≈ $0.00017.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("question", nargs="?")
    p.add_argument("--golden", help="a golden id, e.g. g011 (question + expected pages from data/)")
    p.add_argument("--k", type=int)
    p.add_argument("--use-cache", action="store_true")
    p.add_argument("--json", help="also write the trace as JSON here")
    args = p.parse_args(argv)
    if not args.question and not args.golden:
        p.error("give a question or --golden <id>")

    load_dotenv(".env")
    from src.debug.live_trace import trace_query
    from src.eval.golden import get_entry
    from src.eval.rag_metrics import load_golden_sources
    from src.pipeline.settings import Settings
    from src.rag.qdrant_store import open_index

    settings = Settings()
    index = open_index(str(settings.rag_index))
    expected = ideal = None
    question = args.question
    if args.golden:
        entry = get_entry("data/golden_set.jsonl", args.golden)
        question, ideal = question or entry.question, entry.ideal_answer
        expected = load_golden_sources().get(args.golden)
    tr = asyncio.run(trace_query(question, index, settings, args.k, args.use_cache, expected, ideal))
    print(tr.render())
    if args.json:
        Path(args.json).write_text(tr.to_json(), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
