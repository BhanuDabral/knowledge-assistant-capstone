"""scripts/debug_drill.py — W12 activity: the six-scenario debugging drill (offline, $0).

    python scripts/debug_drill.py list              # the six symptoms
    python scripts/debug_drill.py run S1            # symptom + the full trace: find the first wrong stage
    python scripts/debug_drill.py grade S1 retrieval   # check your bucket: retrieval | generation | prompt | infra
    python scripts/debug_drill.py healthy           # a clean trace, for comparison

The pipeline is synthetic and deterministic (src/debug/drill_pipeline.py, a fictional HR golden set in
data/debug/drill_golden.jsonl): every trace is identical on every machine. The grader reveals the
root cause and fix only after a correct classification. Taxonomy: docs/debugging/rag_failure_taxonomy.md;
workflow: docs/runbooks/rag_debugging.md.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.debug.drill_pipeline import load_golden, run_query  # noqa: E402
from src.debug.scenarios import BUCKETS, SCENARIOS, get, grade  # noqa: E402


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("healthy")
    r = sub.add_parser("run")
    r.add_argument("scenario")
    g = sub.add_parser("grade")
    g.add_argument("scenario")
    g.add_argument("bucket", help=" | ".join(BUCKETS))
    args = p.parse_args(argv)
    golden = load_golden()
    if args.cmd == "list":
        for s in SCENARIOS:
            print(f"{s.id}  {s.title}\n     symptom: {s.symptom}")
    elif args.cmd == "healthy":
        print(run_query(golden["g001"], "healthy", golden).render())
    elif args.cmd == "run":
        s = get(args.scenario.upper())
        print(f"### {s.id} — {s.title}  (question {s.question_id})\nSYMPTOM: {s.symptom}\n")
        print(run_query(golden[s.question_id], s.id, golden).render())
    else:
        ok, msg = grade(args.scenario.upper(), args.bucket)
        print(msg)
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
