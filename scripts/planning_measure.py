"""scripts/planning_measure.py — W17: does planning help on multi-step questions? (rule R2, docs/kpi/wk17-rules.md)

    python -m scripts.planning_measure                          # offline (StubRouter): mechanics only, $0
    python -m scripts.planning_measure --llm --label w17-plan   # gpt-4o-mini, planner off vs always (12 runs)

Every question in data/multistep_set.jsonl runs twice on the graph runtime: planner OFF and planner ALWAYS (the set is
all multi-step, so ALWAYS = what `auto` does on it). Reported per arm: tool calls, cost, latency, plan length, reflection
retries, and the expected-fact check (the numbers from data/document_metadata.csv appear in the answer). That check
is a screen only. Correctness is hand-checked and written into the run report.

With --label: the report goes to docs/eval/runs/<label>.md, a trace per planned run to docs/wk17-planning-traces/,
and the full rows (answers + tool outputs, which hold corpus text) to data/eval_rows/<label>.plan.json (git-ignored).
Traces keep chunk ids, never passage text.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pipeline.settings import Settings  # noqa: E402

DATA = Path("data/multistep_set.jsonl")
REPORTS = Path("docs/eval/runs")
TRACES = Path("docs/wk17-planning-traces")
ROWS = Path("data/eval_rows")


def load_set(path: Path = DATA) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def facts_found(answer: str, check: list[str]) -> bool | None:
    if not check:
        return None
    nums = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", answer.replace(",", ""))]
    return all(any(abs(n - float(c)) <= 0.051 for n in nums) for c in check)        # 19.79 matches 19.8


def safe_obs(step: dict) -> str:
    """A step's output for a committed trace: chunk ids only for search_documents (corpus text stays local)."""
    if step["tool"] == "search_documents":
        ids = re.findall(r"^\[([^\]]+)\]", step["observation"], re.M)
        return f"{len(ids)} passages: " + ", ".join(ids) if ids else step["observation"][:120]
    return " ".join(step["observation"].split())[:200]


def run_arm(agent, rows: list[dict]) -> list[dict]:
    out = []
    for q in rows:
        r = agent.run(q["question"])
        out.append({"id": q["id"], "question": q["question"], "expected": q["expected"],
                    "expected_tools": q["expected_tools"], "planned": r.get("planned", False), "plan": r.get("plan", []),
                    "plan_problems": r.get("plan_problems", []), "tools": [s["tool"] for s in r["steps"]],
                    "statuses": [s["status"] for s in r["steps"]], "reflections": r.get("reflections", 0),
                    "stop_reason": r["stop_reason"], "cost_usd": r["cost_usd"], "latency_s": r["latency_s"],
                    "answer": r["answer"], "facts": facts_found(r["answer"], q["check"]),
                    "steps": r["steps"], "approval": r.get("approval")})
    return out


def summary(rows: list[dict]) -> dict:
    n = len(rows)
    planned = [r for r in rows if r["planned"]]
    return {"n": n, "calls": sum(len(r["tools"]) for r in rows), "cost": round(sum(r["cost_usd"] for r in rows), 6),
            "latency": round(sum(r["latency_s"] for r in rows) / n, 2), "planned": len(planned),
            "plan_len": round(sum(len(r["plan"]) for r in planned) / len(planned), 2) if planned else 0,
            "reflections": sum(r["reflections"] for r in rows),
            "facts": sum(r["facts"] is True for r in rows), "facts_n": sum(r["facts"] is not None for r in rows),
            "cost_limit": sum(r["stop_reason"] == "cost_limit" for r in rows),
            "approvals": sum(r["approval"] is not None for r in rows)}


def trace_md(r: dict, label: str) -> str:
    plan = "\n".join(f"{i}. `{p['tool']}` — {p['purpose']}" for i, p in enumerate(r["plan"], 1)) or "(none)"
    steps = "\n".join(f"{i}. `{s['tool']}({json.dumps(s['args'], ensure_ascii=False)[:140]})` → **{s['status']}** · "
                      f"{safe_obs(s)}" for i, s in enumerate(r["steps"], 1))
    ans = " ".join(r["answer"].split())[:300]
    return (f"# Planning trace `{r['id']}` (run `{label}`)\n\n**Question:** {r['question']}\n\n"
            f"**Meta-decision:** plan (≥ 2 tool intents) · **expected tools:** {', '.join(r['expected_tools'])}\n\n"
            f"## Plan (advisory, validated)\n\n{plan}\n\n"
            + (f"Plan check: {'; '.join(r['plan_problems'])}\n\n" if r["plan_problems"] else "")
            + f"## What the agent did\n\n{steps}\n\nReflection retries: {r['reflections']} · stop: `{r['stop_reason']}` · "
            f"${r['cost_usd']:.5f} · {r['latency_s']:.2f} s\n\n## Answer (first 300 characters)\n\n> {ans}\n\n"
            f"**Expected:** {r['expected']}\n")


def report_md(off: list[dict], on: list[dict], label: str, router: str) -> str:
    so, sn = summary(off), summary(on)
    lines = [f"# Planning run `{label}`", "",
             f"{datetime.now():%Y-%m-%d %H:%M} · graph runtime · router **{router}** · set `{DATA}` (n = {so['n']}) · "
             f"`python -m scripts.planning_measure{' --llm' if router == 'llm' else ''} --label {label}` · rule R2 in "
             "[wk17-rules.md](../../kpi/wk17-rules.md)", "",
             "| Measure | planner OFF | planner ON |", "|---|---|---|",
             f"| Tool calls (total) | {so['calls']} | {sn['calls']} |",
             f"| Cost (total) | ${so['cost']:.5f} | ${sn['cost']:.5f} |",
             f"| Mean latency | {so['latency']:.2f} s | {sn['latency']:.2f} s |",
             f"| Runs planned · mean plan length | {so['planned']} · – | {sn['planned']} · {sn['plan_len']} |",
             f"| Reflection-triggered retries | {so['reflections']} | {sn['reflections']} |",
             f"| Expected numbers present (screen, not a grade) | {so['facts']}/{so['facts_n']} | {sn['facts']}/{sn['facts_n']} |",
             f"| Runs stopped at the cost cap | {so['cost_limit']} | {sn['cost_limit']} |", "",
             "## Per question", "", "| id | arm | tools | plan | facts | answer (first 140 chars) |", "|---|---|---|---|---|---|"]
    for a, rows in (("off", off), ("on", on)):
        for r in rows:
            ans = " ".join(r["answer"].split())[:140].replace("|", "\\|")
            plan = " → ".join(p["tool"] for p in r["plan"]) or "–"
            f = {True: "✓", False: "✗", None: "hand"}[r["facts"]]
            lines.append(f"| {r['id']} | {a} | {' → '.join(r['tools']) or '(none)'} | {plan} | {f} | {ans} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--llm", action="store_true")
    p.add_argument("--label")
    p.add_argument("--index", help="index spec (default: PIPELINE_RAG_INDEX)")
    p.add_argument("--rerender", action="store_true", help="rebuild the report and traces from the saved rows, $0")
    args = p.parse_args(argv)
    if args.rerender:
        saved = json.loads((ROWS / f"{args.label}.plan.json").read_text(encoding="utf-8"))
        check = {q["id"]: q["check"] for q in load_set()}
        for rows in saved.values():
            for r in rows:
                r["facts"] = facts_found(r["answer"], check[r["id"]])
        _write(saved, args.label, "llm")
        return 0
    from src.agents.agent import build_agent
    from src.agents.approvals import ApprovalLog
    settings = Settings()
    if args.llm:
        from src.rag.qdrant_store import open_index
        index = open_index(args.index or str(settings.rag_index))
    else:
        from scripts import failure_gauntlet as fg
        index = fg._tiny_index()
    rows = load_set()
    arms = {}
    for mode in ("off", "always"):
        agent = build_agent(index, settings, use_llm=args.llm, runtime="graph", planner=mode,
                            approvals=ApprovalLog(Path("data/eval_rows/plan_measure_approvals.db")))
        arms[mode] = run_arm(agent, rows)
    _write(arms, args.label, "llm" if args.llm else "stub")
    return 0


def _write(arms: dict, label: str | None, router: str) -> None:
    md = report_md(arms["off"], arms["always"], label or "(unlabelled)", router)
    hand = Path(f"docs/eval/runs/{label}.handcheck.md") if label else None
    if hand and hand.exists():
        md += "\n" + hand.read_text(encoding="utf-8")
    print(md)
    if label:
        args = argparse.Namespace(label=label)
        REPORTS.mkdir(parents=True, exist_ok=True)
        (REPORTS / f"{args.label}.md").write_text(md, encoding="utf-8")
        TRACES.mkdir(parents=True, exist_ok=True)
        for r in arms["always"]:
            if r["planned"]:
                (TRACES / f"{r['id']}.md").write_text(trace_md(r, args.label), encoding="utf-8")
        ROWS.mkdir(parents=True, exist_ok=True)
        (ROWS / f"{args.label}.plan.json").write_text(json.dumps(arms, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"wrote {REPORTS / (args.label + '.md')}, traces in {TRACES}/, rows in {ROWS}/ (git-ignored)")


if __name__ == "__main__":
    raise SystemExit(main())
