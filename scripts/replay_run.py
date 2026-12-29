"""scripts/replay_run.py — W22: record an agent run, replay it for free, and read where it went wrong.

    python -m scripts.replay_run record "What are the four FEAT principles?" --tools better --out data/recordings/feat.json
    python -m scripts.replay_run from-rows w21-graph-kpi5-better doc_1 --tools better --out data/recordings/doc_1.json
    python -m scripts.replay_run replay data/recordings/doc_1.json --times 3
    python -m scripts.replay_run replay data/recordings/doc_1.json --inject 1 '{"query": "zzz", "k": 3, "publisher": "IMDA"}'
    python -m scripts.replay_run cost data/recordings/feat.json

  record     one live run (gpt-4o-mini, about $0.0005-0.002)
  from-rows  a recording from a stored KPI-5 run: no new model call at all
  replay     recorded decisions, real tools: no model call. A search still embeds its query (~$0.0000003)
  cost       model calls and cost by (agent, decision)

Recordings can quote an answer, so data/recordings/ is git-ignored, like data/eval_rows/. The trace printed by replay
holds ids and sizes only; --jsonl saves it. A replay writes to no real table: emails, approvals and tickets go to a
temporary folder.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.debug.replay import (Recording, cost_by_tool, failure_stage, from_row, jsonl, record, replay,  # noqa: E402
                              replay_agent, signature, stalls)


def _index_settings():
    from dotenv import load_dotenv
    load_dotenv(".env")
    from scripts.seed_db import ensure_db
    from src.pipeline.settings import Settings
    from src.rag.qdrant_store import open_index
    s = Settings()
    ensure_db()
    return (open_index(str(s.rag_index)) if s.rag_index else None), s


def report(r: dict, rec: Recording) -> str:
    fs, st = failure_stage(r["steps"]), stalls(r["steps"])
    return "\n".join([
        jsonl(r), "",
        f"  stop reason:    {r['stop_reason']}",
        "  failure stage:  " + (f"step {fs['step']} ({fs['tool']}): {fs['why']}" if fs else "none: every step worked"),
        "  stalled steps:  " + (", ".join(map(str, st)) + " (passages returned, none of them new)" if st else "none"),
        f"  same as recorded: {r['replay']['same_signature']}"
        + ("  · the run asked for a decision that was not recorded" if r["replay"]["exhausted"] else "")
        + (f"  · {r['replay']['unused']} recorded decision(s) not used" if r["replay"]["unused"] else "")])


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("record")
    a.add_argument("question")
    b = sub.add_parser("from-rows")
    b.add_argument("label")
    b.add_argument("id")
    for x in (a, b):
        x.add_argument("--tools", choices=("base", "better"), default="base")
        x.add_argument("--out", type=Path, required=True)
    c = sub.add_parser("replay")
    c.add_argument("file", type=Path)
    c.add_argument("--times", type=int, default=1)
    c.add_argument("--inject", nargs=2, metavar=("STEP", "ARGS_JSON"))
    c.add_argument("--jsonl", type=Path)
    d = sub.add_parser("cost")
    d.add_argument("file", type=Path)
    args = p.parse_args(argv)

    if args.cmd == "record":
        index, settings = _index_settings()
        from src.agents.agent import build_agent
        with tempfile.TemporaryDirectory() as tmp:            # a recording must not send or escalate for real either
            agent = replay_agent(index, settings, args.tools, tmp)
            agent.router = build_agent(index, settings, use_llm=True, tool_set=args.tools).router
            r, rec = record(agent, args.question, tool_set=args.tools)
        rec.save(args.out)
        print(jsonl(r), f"\n\n  {len(rec.decisions)} decisions · ${r['cost_usd']:.6f} · saved {args.out}", sep="")
        return 0
    if args.cmd == "from-rows":
        rows = json.loads(Path(f"data/eval_rows/{args.label}.agent.json").read_text(encoding="utf-8"))
        qs = [json.loads(x) for x in Path("data/tool_selection_set.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        rec = from_row(next(x for x in rows if x["id"] == args.id), args.label, args.tools,
                       next(q["question"] for q in qs if q["id"] == args.id))
        rec.save(args.out)
        print(f"  {len(rec.decisions)} decisions from {rec.source} · signature {rec.signature} · saved {args.out}")
        return 0
    rec = Recording.load(args.file)
    if args.cmd == "cost":
        rows = cost_by_tool(rec)
        for agent_name, what, n, usd in rows:
            print(f"  {agent_name:8} {what:22} {n} call(s)  ${usd:.6f}")
        print(f"  {'total':31} {sum(x[2] for x in rows)} call(s)  ${sum(x[3] for x in rows):.6f}")
        return 0
    if args.inject:
        rec = rec.inject(int(args.inject[0]), args=json.loads(args.inject[1]))
        print(f"  {rec.source}\n")
    index, settings = _index_settings()
    sigs = []
    with tempfile.TemporaryDirectory() as tmp:
        agent = replay_agent(index, settings, rec.tool_set, tmp, rec.runtime)
        for i in range(args.times):
            r = replay(agent, rec)
            sigs.append([signature(r["steps"]), jsonl(r)])
            if i == 0:
                print(report(r, rec))
    if args.times > 1:
        print(f"  replayed {args.times} times: {'identical every time' if all(s == sigs[0] for s in sigs) else 'NOT identical'}")
    if args.jsonl:
        args.jsonl.parent.mkdir(parents=True, exist_ok=True)
        args.jsonl.write_text(sigs[0][1] + "\n", encoding="utf-8")
        print(f"  trace saved {args.jsonl}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
