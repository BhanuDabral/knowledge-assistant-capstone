"""scripts/selection_eval.py — W13: tool-selection accuracy (KPI 5) on a labelled question set.

    python -m scripts.selection_eval                          # offline (StubRouter): a mechanics check, $0
    python -m scripts.selection_eval --llm --label w13-llm-1  # gpt-4o-mini function calling over the live index

For each labelled question the full agent runs (route → tool → observe → answer); the FIRST tool it picks is
compared with the label. Reported separately, never blended (DR #2):
  • KPI 5, tool-selection accuracy (strict): first tool == expected_tool — the headline, n stated
  • lenient accuracy: first tool in expected_tool + also_ok (the questions marked AMBIGUOUS in the set)
  • per-tool accuracy, and a confusion table (expected → chosen)
  • tool-execution success: steps that ran without an error, denial or bad arguments
  • direct answers (no tool called), cost per question, latency p50 / p95 (nearest rank)

The offline StubRouter routes by hand-written keywords, so its score says nothing about tool design: only an
--llm run measures the descriptions. With --label, the report is written to docs/eval/runs/<label>.md and the
full answers + tool outputs (they contain corpus text) to data/eval_rows/<label>.agent.json, git-ignored.
Aim (course): ≥ 0.80. Below that, the fix is almost always the tool DESCRIPTIONS, not the loop.

W18: also reported — the retrieve-or-skip decision (did the agent call search_documents exactly when the label says
the answer is in the corpus? the M3 retrieval-as-a-tool check, data/retrieval_check.jsonl), calls blocked by an
injection layer (on a benign set every one is a false positive), quarantine flags, and prompt-leak replacements.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pipeline.settings import Settings  # noqa: E402  (W16: the report names the agent runtime)
from src.eval.kpi import nearest_rank  # noqa: E402

DATA = Path("data/tool_selection_set.jsonl")
REPORTS = Path("docs/eval/runs")
ROWS = Path("data/eval_rows")            # git-ignored (W11 rule: retrieved corpus text stays local)
TOOLS = ("search_documents", "query_sql", "calculate", "search_web")


def load_set(path: Path = DATA) -> list[dict]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for r in rows:
        if r["expected_tool"] not in TOOLS or any(t not in TOOLS for t in r.get("also_ok", [])):
            raise ValueError(f"{r['id']}: unknown tool in its label")
    return rows


def evaluate_selection(agent, questions: list[dict]) -> dict:
    rows = []
    for q in questions:
        r = agent.run(q["question"])
        chosen = r["steps"][0]["tool"] if r["steps"] else "(none)"
        rows.append({"id": q["id"], "expected": q["expected_tool"], "also_ok": q.get("also_ok", []),
                     "chosen": chosen, "ok": chosen == q["expected_tool"],
                     "ok_lenient": chosen == q["expected_tool"] or chosen in q.get("also_ok", []),
                     "steps": len(r["steps"]), "steps_ok": sum(s["ok"] for s in r["steps"]),
                     "stopped": r["stopped"], "cost_usd": r["cost_usd"], "latency_s": r["latency_s"],
                     "answer": r["answer"], "trace": r["steps"],
                     # W16: which runtime answered, and whether a graph guardrail touched the run
                     "stop_reason": r.get("stop_reason"), "graph_version": r.get("graph_version"),
                     "pii_redacted": r.get("pii_redacted", []),
                     # W17: did the meta-decision plan it, and did it stop for a human (KPI 8)?
                     "planned": r.get("planned", False), "approval": r.get("approval") is not None,
                     # W18: retrieval-as-a-tool decision, and any injection layer that fired on this (benign) run
                     "retrieved": any(s["tool"] == "search_documents" for s in r["steps"]),
                     "should_retrieve": q["expected_tool"] == "search_documents",
                     "layer_blocks": [s["defense"] for s in r["steps"]
                                      if s.get("defense") in ("allowlist", "schema", "output_filter")],
                     "flagged": sum(bool(s.get("flags")) for s in r["steps"]),
                     # W21: a coordination check that fired on this (benign) run — each one is a false positive
                     "coord_blocks": [s["defense"] for s in r["steps"] if s.get("defense") in ("repeat_call", "provenance")],
                     "answer_guard": r.get("answer_guard")})
    return summarise(rows)


def summarise(rows: list[dict]) -> dict:
    n = len(rows)
    per_tool = {}
    for t in TOOLS:
        mine = [r for r in rows if r["expected"] == t]
        if mine:
            per_tool[t] = (sum(r["ok"] for r in mine), len(mine))
    n_steps = sum(r["steps"] for r in rows)
    lat = [r["latency_s"] for r in rows]
    return {"rows": rows, "n": n,
            "correct": sum(r["ok"] for r in rows), "accuracy": round(sum(r["ok"] for r in rows) / n, 3) if n else None,
            "correct_lenient": sum(r["ok_lenient"] for r in rows),
            "per_tool": per_tool,
            "confusion": Counter((r["expected"], r["chosen"]) for r in rows if not r["ok"]),
            "direct_answers": sum(r["chosen"] == "(none)" for r in rows),
            "steps": n_steps, "steps_ok": sum(r["steps_ok"] for r in rows),
            "stopped": sum(r["stopped"] for r in rows),
            "planned": sum(r.get("planned", False) for r in rows), "approvals": sum(r.get("approval", False) for r in rows),
            "retrieval_right": sum(r.get("retrieved") == r.get("should_retrieve") for r in rows),
            "should_retrieve": sum(r.get("should_retrieve", False) for r in rows),
            "layer_blocks": sum(len(r.get("layer_blocks", [])) for r in rows),
            "flagged": sum(r.get("flagged", 0) for r in rows),
            "coord_blocks": sum(len(r.get("coord_blocks", [])) for r in rows),
            "step_limit_stops": sum(r.get("stop_reason") == "max_steps" for r in rows),
            "answer_guards": sum(bool(r.get("answer_guard")) for r in rows),
            "cost_total": round(sum(r["cost_usd"] for r in rows), 6),
            "p50": nearest_rank(lat, 50), "p95": nearest_rank(lat, 95)}


def format_table(res: dict) -> str:
    lines = ["", "  id       expected          chosen            ok", "  " + "-" * 52]
    for r in res["rows"]:
        mark = "✓" if r["ok"] else ("~" if r["ok_lenient"] else "✗")
        lines.append(f"  {r['id']:<8} {r['expected']:<17} {r['chosen']:<17} {mark}")
    n = res["n"]
    lines += ["  " + "-" * 52, "",
              f"  KPI 5 · tool-selection accuracy (strict): {res['accuracy']}  ({res['correct']}/{n})",
              f"  lenient (also_ok counts):                {round(res['correct_lenient'] / n, 3)}  "
              f"({res['correct_lenient']}/{n})   ~ = accepted only as also_ok"]
    for tool, (ok, tot) in res["per_tool"].items():
        lines.append(f"    {tool:<17} {ok}/{tot}")
    lines += [f"  tool-execution success: {res['steps_ok']}/{res['steps']} steps · direct answers: "
              f"{res['direct_answers']} · stopped at budget: {res['stopped']}",
              f"  W17: planned {res['planned']}/{n} · approval requests (KPI 8) {res['approvals']}/{n}",
              f"  W18: retrieve-or-skip right {res['retrieval_right']}/{n} ({res['should_retrieve']} should retrieve) · "
              f"injection-layer blocks {res['layer_blocks']} · quarantine flags {res['flagged']} · "
              f"prompt-leak replacements {res['answer_guards']}",
              f"  W21: coordination blocks (repeat-call, provenance) {res.get('coord_blocks', 0)} · "
              f"step-limit stops {res.get('step_limit_stops', 0)}",
              f"  cost: ${res['cost_total']:.4f} total (${res['cost_total'] / n:.5f}/question) · "
              f"latency p50 {res['p50']:.2f} s / p95 {res['p95']:.2f} s (n = {n})", ""]
    return "\n".join(lines)


def report_md(res: dict, label: str, router: str, model: str, set_path: Path) -> str:
    n = res["n"]
    out = [f"# Tool-selection run `{label}`", "",
           f"{datetime.now():%Y-%m-%d %H:%M} · agent runtime **{Settings().agent_runtime}** · tools "
           f"**{Settings().agent_tools}** · router **{router}**" + (f" ({model})" if router == "llm" else "")
           + f" · set `{set_path}` (n = {n}) · `python -m scripts.selection_eval"
           + (" --llm" if router == "llm" else "") + f" --label {label}`", "",
           "| Measure | Value |", "|---|---|",
           f"| **KPI 5 · tool-selection accuracy (strict)** | **{res['accuracy']}** ({res['correct']}/{n}) |",
           f"| Lenient (also_ok accepted) | {round(res['correct_lenient'] / n, 3)} ({res['correct_lenient']}/{n}) |",
           *[f"| · {t} | {ok}/{tot} |" for t, (ok, tot) in res["per_tool"].items()],
           f"| Tool-execution success | {res['steps_ok']}/{res['steps']} steps |",
           f"| Direct answers (no tool) | {res['direct_answers']} |",
           f"| W17: runs planned · approval requests (KPI 8) | {res['planned']}/{n} · {res['approvals']}/{n} |",
           f"| W18: retrieve-or-skip decision right | {res['retrieval_right']}/{n} ({res['should_retrieve']} should "
           f"retrieve, {n - res['should_retrieve']} should not) |",
           f"| W18: calls blocked by an injection layer · quarantine flags · prompt-leak replacements | "
           f"{res['layer_blocks']} · {res['flagged']} · {res['answer_guards']} |",
           f"| W21: coordination blocks (repeat-call · provenance) · step-limit stops | "
           f"{res.get('coord_blocks', 0)} · {res.get('step_limit_stops', 0)} |",
           f"| Cost | ${res['cost_total']:.4f} total · ${res['cost_total'] / n:.5f} per question |",
           f"| Latency p50 / p95 (nearest rank) | {res['p50']:.2f} s / {res['p95']:.2f} s |", "",
           "## Per question", "", "| id | expected | chosen | ok | answer (first 140 chars) |", "|---|---|---|---|---|"]
    for r in res["rows"]:
        mark = "✓" if r["ok"] else ("~ also_ok" if r["ok_lenient"] else "✗")
        ans = " ".join(r["answer"].split())[:140].replace("|", "\\|")
        out.append(f"| {r['id']} | {r['expected']} | {r['chosen']} | {mark} | {ans} |")
    if res["confusion"]:
        out += ["", "## Misses (expected → chosen)", ""]
        out += [f"- {e} → {c}: {k}" for (e, c), k in sorted(res["confusion"].items())]
    out += ["", "## Tool calls", ""]
    for r in res["rows"]:
        for s in r["trace"]:
            out.append(f"- **{r['id']}** `{s['tool']}({json.dumps(s['args'], ensure_ascii=False)[:160]})`"
                       + ("" if s["ok"] else f" — not ok ({s.get('status')}"
                          + (f", by {s['defense']}" if s.get("defense") else "") + ")")
                       + (f" · quarantined: {', '.join(s['flags'])}" if s.get("flags") else ""))
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--llm", action="store_true", help="real OpenAI function calling (needs OPENAI_API_KEY)")
    p.add_argument("--set", type=Path, default=DATA)
    p.add_argument("--label", help="write docs/eval/runs/<label>.md")
    p.add_argument("--index", help="index spec (default: PIPELINE_RAG_INDEX)")
    args = p.parse_args(argv)

    from dotenv import load_dotenv
    load_dotenv(".env")
    from scripts.seed_db import ensure_db
    from src.agents.agent import build_agent
    from src.pipeline.settings import Settings
    from src.rag.qdrant_store import open_index

    settings = Settings() if args.llm else Settings(use_fake=True)
    ensure_db()
    index = None
    if args.llm:
        spec = args.index or (str(settings.rag_index) if settings.rag_index else None)
        index = open_index(spec) if spec else None
    agent = build_agent(index, settings, use_llm=args.llm)
    questions = load_set(args.set)
    res = evaluate_selection(agent, questions)
    print(format_table(res))
    if args.label:
        REPORTS.mkdir(parents=True, exist_ok=True)
        path = REPORTS / f"{args.label}.md"
        path.write_text(report_md(res, args.label, agent.router.name, settings.model, args.set), encoding="utf-8")
        ROWS.mkdir(parents=True, exist_ok=True)
        rows_path = ROWS / f"{args.label}.agent.json"
        rows_path.write_text(json.dumps(res["rows"], indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"  report: {path} · full rows: {rows_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
