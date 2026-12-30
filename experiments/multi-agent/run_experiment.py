"""experiments/multi-agent/run_experiment.py — M4: one agent against a supervisor with two workers, same questions.

    python experiments/multi-agent/run_experiment.py run --arm single --n 1        # paid: about $0.03
    python experiments/multi-agent/run_experiment.py run --arm team   --n 1        # paid: about $0.07
    ../.venvs/ragas-eval/bin/python scripts/run_ragas_eval.py score --label m4-team-1 --metrics faithfulness   # paid
    python scripts/run_ragas_eval.py report --label m4-team-1                      # paid: the W5 judge, about $0.08
    python experiments/multi-agent/run_experiment.py compare                       # free: docs/eval/runs/m4-compare.md

Three sets per run: the 20 golden questions (scored by the judge), the 20 labelled tool questions (KPI 5) and the 6
multi-step questions, which are where several agents have their best chance. Rules: docs/experiments/m4-rules.md.
Answers and passages go to data/eval_rows/ (git-ignored); the comparison holds ids and numbers only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]

from src.eval.kpi import nearest_rank  # noqa: E402

ROWS = ROOT / "data" / "eval_rows"
PATHS = {"single": "single_agent_m4", "team": "supervisor_2_workers"}
_HIT = re.compile(r"^\[[^\]]+:p\d+:c\d+\] (.+?) p\.(\d+)(?:–(\d+))?: ", re.M)


def passages_read(steps: list[dict]) -> list[dict]:
    """Every passage a run read, as (document, pages), from its successful searches."""
    return [{"source": d, "page_start": int(a), "page_end": int(b or a)} for s in steps
            if s["tool"] == "search_documents" and s["status"] == "ok" for d, a, b in _HIT.findall(s["observation"])]


def llm_calls(r: dict) -> int:
    """Model calls in one run. The team counts its own; the single agent makes one per step, one to answer, one to plan."""
    return r["llm_calls"] if "llm_calls" in r else len(r["steps"]) + (r["stop_reason"] == "final") + bool(r.get("planned"))


# ─── run ──────────────────────────────────────────────────────────────────────
def cmd_run(args) -> int:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    from scripts.planning_measure import facts_found, load_set as load_multistep
    from scripts.selection_eval import evaluate_selection, load_set
    from src.agents.agent import build_agent
    from src.eval.golden import load_golden
    from src.eval.harness import GOLDEN_PATH, agent_row, live_kb_version
    from src.eval.rag_metrics import load_golden_sources, retrieval_hit
    from src.pipeline.settings import Settings
    from src.rag.qdrant_store import open_index

    label = f"m4-{args.arm}-{args.n}"
    if (ROWS / f"{label}.json").exists():
        raise SystemExit(f"{label} exists: a run is never overwritten")
    settings = Settings()
    index = open_index(str(settings.rag_index))
    if args.arm == "single":
        agent = build_agent(index, settings, runtime="graph", tool_set="base", outbox_db=ROWS / f"{label}.outbox.db")
    else:
        from supervisor import build_team
        agent = build_team(index, settings)
    from src.agents.graph import scrub_question
    scrub_question("warm up")                    # loads the PII detector (seconds), so no question's latency includes it
    spent = 0.0

    def ask(qid: str, question: str) -> dict:
        nonlocal spent
        if spent >= args.max_usd:
            raise SystemExit(f"stopped: ${spent:.4f} spent, the limit is ${args.max_usd}")
        r = agent.run(question)
        spent += r["cost_usd"]
        print(f"  {qid:<8} {r['latency_s']:>6.2f} s  ${r['cost_usd']:.6f}  {llm_calls(r)} calls  "
              f"{' → '.join(s['tool'] for s in r['steps']) or '(no tool)'}  {r['stop_reason']}", flush=True)
        return r

    kb, expected = live_kb_version(index), load_golden_sources(ROOT / "data" / "golden_sources.json")
    rows = []
    for e in load_golden(GOLDEN_PATH)[: args.limit]:
        r = ask(e.id, e.question)
        row = agent_row(e, r, kb, PATHS[args.arm])
        row.update(mode="live", llm_calls=llm_calls(r), workers=[h["worker"] for h in r.get("handoffs", [])],
                   page_hit=retrieval_hit(passages_read(r["steps"]), expected[e.id])[1], handoffs=r.get("handoffs", []))
        rows.append(row)
    tool_set = load_set(ROOT / "data" / "tool_selection_set.jsonl")[: args.limit]
    done = {q["question"]: ask(q["id"], q["question"]) for q in tool_set}
    replay = type("Replay", (), {"run": staticmethod(lambda q: done[q])})        # score the stored runs, no second call
    sel = evaluate_selection(replay, tool_set)
    for r in sel["rows"]:
        full = done[next(q["question"] for q in tool_set if q["id"] == r["id"])]
        r.update(llm_calls=llm_calls(full), workers=[h["worker"] for h in full.get("handoffs", [])])
    multi = []
    for q in load_multistep(ROOT / "data" / "multistep_set.jsonl")[: args.limit]:
        r = ask(q["id"], q["question"])
        multi.append({"id": q["id"], "facts": facts_found(r["answer"], q["check"]), "answer": r["answer"],
                      "expected": q["expected"], "steps": [[s["tool"], s["status"], s["args"], s["observation"]] for s in r["steps"]],
                      "handoffs": r.get("handoffs", []), "llm_calls": llm_calls(r), "cost_usd": r["cost_usd"],
                      "latency_s": r["latency_s"], "stop_reason": r["stop_reason"], "planned": bool(r.get("planned"))})
    ROWS.mkdir(parents=True, exist_ok=True)
    run = {"label": label, "created": time.strftime("%Y-%m-%d %H:%M"), "kind": "golden", "mode": "live",
           "path": PATHS[args.arm], "rows": rows, "tool_rows": sel["rows"], "multistep": multi,
           "settings": {"index": str(settings.rag_index), "retrieval": "dense (search_documents tool)", "k": 3,
                        "model": settings.model, "runtime": "graph" if args.arm == "single" else "supervisor + 2 workers",
                        "planner": getattr(agent, "planner", "supervisor"), "router": "llm", "web": "offline fixtures"
                        if next(t for t in agent.tools if t.name == "search_web").offline else "Tavily",
                        "tools": [t.name for t in agent.tools]}}
    (ROWS / f"{label}.json").write_text(json.dumps(run, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"{label}: {len(rows)} golden + {len(tool_set)} tool + {len(multi)} multi-step questions · ${spent:.4f}")
    return 0


# ─── compare ──────────────────────────────────────────────────────────────────
def stats(run: dict) -> dict:
    """One run's numbers. Cost, latency and calls are over the 40 golden and tool questions."""
    rows, tools, multi = run["rows"], run["tool_rows"], run["multistep"]
    judged = all("task_success" in r for r in rows)                              # None = the judge has not seen this run
    passed = [r for r in rows if r.get("task_success")]
    faith = [r["scores"]["faithfulness"] for r in rows if (r.get("scores") or {}).get("faithfulness") is not None]
    lat = [r["latency_ms"] / 1000 for r in rows] + [r["latency_s"] for r in tools]
    both = rows + tools
    n_steps = sum(len(r["tool_steps"]) for r in rows) + sum(r["steps"] for r in tools)
    ok = sum(s["status"] == "ok" for r in rows for s in r["tool_steps"]) + sum(r["steps_ok"] for r in tools)
    return {"success": len(passed) if judged else None,
            # the judge can pass an "I could not find it" on a question the documents do answer; this count does not
            "answered": sum(not (r["declined"] and r["bucket"] != "edge") for r in passed) if judged else None,
            "accuracy": sum(r["accuracy"] for r in rows) / len(rows) if judged else None,
            "grounded_judge": sum(r["groundedness"] >= 3 for r in rows) if judged else None,
            "faithfulness": sum(faith) / len(faith) if faith else float("nan"), "n_faith": len(faith),
            "hits": sum(bool(r["page_hit"]) for r in rows), "selection": sum(r["ok"] for r in tools),
            "tool_ok": ok / n_steps if n_steps else 1.0, "n_steps": n_steps,
            "cost": sum(r["cost_usd"] for r in both) / len(both), "p50": nearest_rank(lat, 50), "p95": nearest_rank(lat, 95),
            "calls": sum(r["llm_calls"] for r in both) / len(both), "facts": sum(m["facts"] is True for m in multi),
            "ms_cost": sum(m["cost_usd"] for m in multi) / len(multi), "ms_calls": sum(m["llm_calls"] for m in multi) / len(multi),
            "ms_latency": sum(m["latency_s"] for m in multi) / len(multi),
            "stopped": sum(r["stop_reason"] != "final" for r in rows + tools + multi),
            "no_tool": sum(not r["tool_steps"] for r in rows), "declined": sum(bool(r["declined"]) for r in rows) if judged else None}


def mean_of(values: list) -> float:
    """The mean of the runs that have a value."""
    got = [v for v in values if v is not None]
    return sum(got) / len(got) if got else float("nan")


def decide(single: dict, team: dict, regressions: int) -> dict:
    """The rules of docs/experiments/m4-rules.md, on means of the runs. All three must pass, so one failure settles it."""
    d1 = (team["success"] - single["success"] >= 2 or team["accuracy"] - single["accuracy"] >= 0.25) and regressions <= 1
    d2 = (team["faithfulness"] >= single["faithfulness"] - 0.05 and team["hits"] >= single["hits"] - 1
          and team["selection"] >= single["selection"] - 1)
    d3 = team["cost"] <= 1.5 * single["cost"] and team["p95"] <= 1.5 * single["p95"]
    return {"D1": bool(d1), "D2": bool(d2), "D3": bool(d3), "adopt": bool(d1 and d2 and d3)}


def cmd_compare(args) -> int:
    runs = {a: [json.loads((ROWS / f"m4-{a}-{n}.json").read_text()) for n in args.runs] for a in PATHS}
    st = {a: [stats(r) for r in rs] for a, rs in runs.items()}
    mean = {a: {k: mean_of([s[k] for s in ss]) for k in ss[0]} for a, ss in st.items()}
    won = {a: {r["id"]: [next(x for x in run["rows"] if x["id"] == r["id"]).get("task_success") for run in rs]
               for r in rs[0]["rows"]} for a, rs in runs.items()}
    unjudged = [r["label"] for a, rs in runs.items() for r, s in zip(rs, st[a]) if s["success"] is None]
    seen = {a: {i: [w for w in ws if w is not None] for i, ws in q.items()} for a, q in won.items()}
    worse = [i for i in seen["single"] if all(seen["single"][i]) and not any(seen["team"][i])]
    fixed = [i for i in seen["single"] if all(seen["team"][i]) and not any(seen["single"][i])]
    rules = decide(mean["single"], mean["team"], len(worse))
    spec = [("Task success, of 20", "success", "{:.4g}"),
            ("Task success without refusals of answerable questions, of 20", "answered", "{:.4g}"), ("Judge accuracy (1–4)", "accuracy", "{:.2f}"),
            ("Grounded answers by the judge, of 20", "grounded_judge", "{:.4g}"), ("Faithfulness (RAGAS)", "faithfulness", "{:.2f}"),
            ("Retrieval page hit, of 18", "hits", "{:.4g}"), ("Tool selection (KPI 5), of 20", "selection", "{:.4g}"),
            ("Tool steps that ran", "tool_ok", "{:.1%}"), ("Cost per query", "cost", "${:.6f}"), ("Latency p50, s", "p50", "{:.2f}"),
            ("Latency p95, s", "p95", "{:.2f}"), ("Model calls per question", "calls", "{:.2f}"),
            ("Golden questions answered with no tool", "no_tool", "{:.4g}"), ("Declined, of 20", "declined", "{:.4g}"),
            ("Stopped by a limit, of 46", "stopped", "{:.4g}"), ("Multi-step: facts found, of 5 checkable", "facts", "{:.4g}"),
            ("Multi-step: cost", "ms_cost", "${:.6f}"), ("Multi-step: model calls", "ms_calls", "{:.2f}"),
            ("Multi-step: mean seconds", "ms_latency", "{:.2f}")]
    out = ["# M4 — one agent against a supervisor with two workers\n",
           f"Runs: {', '.join(r['label'] + ' (' + r['created'] + ')' for rs in runs.values() for r in rs)}. "
           "Written by `experiments/multi-agent/run_experiment.py compare`; no model calls.\n",
           "| | Single, each run | Team, each run | Single, mean | Team, mean | Team ÷ single |", "|---|---|---|---|---|---|"]
    for name, k, f in spec:
        a, b = mean["single"][k], mean["team"][k]
        one, two = (" · ".join("not judged" if s[k] is None else f.format(s[k]) for s in st[arm]) for arm in PATHS)
        out.append(f"| {name} | {one} | {two} | {f.format(a)} | {f.format(b)} | {f'{b / a:.2f}×' if a else '—'} |")
    if unjudged:
        out += ["", f"**Not judged: {', '.join(unjudged)}.** Rows that need the judge use the other runs only, and D1 is open. "
                "D2 and D3 do not need the judge."]
    if unjudged and rules["D2"] and rules["D3"]:
        raise SystemExit(f"judge {', '.join(unjudged)} first: the decision depends on D1")
    every = "every judged run" if unjudged else "both runs"
    out += ["", f"- The team succeeds in {every}, the single agent in none: {', '.join(fixed) or 'none'}",
            f"- The single agent succeeds in {every}, the team in none: {', '.join(worse) or 'none'}", "",
            "| Rule | Pass |", "|---|---|", *[f"| {k} | {'open' if k == 'D1' and unjudged else 'yes' if rules[k] else '**no**'} |" for k in ("D1", "D2", "D3")], "",
            f"**Decision by the rules: {'adopt the team' if rules['adopt'] else 'keep the single agent'}.**", "",
            "| Question | " + " | ".join(r["label"] for rs in runs.values() for r in rs) + " |", "|---|" + "---|" * (2 * len(args.runs))]
    for i in won["single"]:
        out.append(f"| {i} | " + " | ".join("—" if w is None else "✓" if w else "✗" for a in PATHS for w in won[a][i]) + " |")
    text = "\n".join(out) + "\n"
    print(text)
    (ROOT / "docs" / "eval" / "runs" / "m4-compare.md").write_text(text, encoding="utf-8")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--arm", choices=tuple(PATHS), required=True)
    r.add_argument("--n", type=int, required=True)
    r.add_argument("--limit", type=int, help="the first N questions of each set (a smoke test; use --n 0)")
    r.add_argument("--max-usd", type=float, default=0.15)
    c = sub.add_parser("compare")
    c.add_argument("--runs", type=int, nargs="+", default=[1, 2])
    args = p.parse_args(argv)
    return {"run": cmd_run, "compare": cmd_compare}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
