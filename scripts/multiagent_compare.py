"""scripts/multiagent_compare.py — W19: single agent vs a supervisor + workers, on the capstone's real traces. $0.

The W19 notebooks count LLM calls for generic tasks. This applies the same counting method to the questions the
capstone agent actually ran (stored rows, no new model calls):

  - single agent (as built): one router call per tool call + one for the final answer, + one if it planned (W17);
  - supervisor + workers (paper design, docs/wk19-multi-agent-design.md): the supervisor decomposes (1 call), each
    worker that gets work plans (1), makes its tool calls (1 each) and returns a result (1), and the supervisor
    synthesises (1). This is the notebook's model. A "lean" variant drops the worker's separate plan call (a
    tool-calling worker can plan inside its first call), so the multiplier is reported as a range.

Each tool goes to the worker that owns it (WORKERS_3 or WORKERS_2), so a question that needs two workers pays for
two. Cost per call and latency per call are measured from the same rows (cost includes the query embedding, under
1% of it). Latency is a proxy: calls on the critical path × measured seconds per call.

Usage:
  python -m scripts.multiagent_compare            # writes docs/eval/runs/wk19-multiagent-compare.md
  python -m scripts.multiagent_compare --print    # print only
Inputs (git-ignored, from earlier live runs): data/eval_rows/m3-graph-kpi5.agent.json (20 single-tool questions,
M3) and data/eval_rows/w17-plan.plan.json (6 multi-step questions, planning off and always on, W17).
"""
from __future__ import annotations

import argparse
import json
import statistics
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROWS = ROOT / "data" / "eval_rows"
OUT = ROOT / "docs" / "eval" / "runs" / "wk19-multiagent-compare.md"

# the paper design: which worker owns which tool
WORKERS_3 = {"search_documents": "documents", "query_sql": "data", "calculate": "data",
             "search_web": "outreach", "send_answer_email": "outreach"}
WORKERS_2 = {"search_documents": "retrieval", "search_web": "retrieval",
             "query_sql": "actions", "calculate": "actions", "send_answer_email": "actions"}


# ─── the notebook's model, kept so the tests can check it reproduces 15 vs 36 ───────────────────────────
def notebook_single(steps: list) -> int:
    return len(steps) + 1


def notebook_supervisor_worker(steps: list, n_workers: int = 2) -> int:
    """W19 Notebook 1: steps split round-robin across workers."""
    calls = 2                                              # decompose + synthesise
    for w in (steps[i::n_workers] for i in range(n_workers)):
        if w:
            calls += 1 + len(w) + 1                        # plan + steps + hand-off back
    return calls


# ─── the capstone version: tools go to the worker that owns them ──────────────────────────────────────
def single_calls(tools: list[str], planned: bool = False) -> int:
    """The built agent: one router call per tool call, one for the answer, one for a plan if it planned."""
    return len(tools) + 1 + (1 if planned else 0)


def by_worker(tools: list[str], workers: dict[str, str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for t in tools:
        w = workers.get(t, "other")
        out[w] = out.get(w, 0) + 1
    return out


def multi_calls(tools: list[str], workers: dict[str, str], lean: bool = False) -> int:
    """Supervisor decompose (1) + per active worker [plan (1, not when lean) + its tool calls + return (1)] +
    synthesise (1). A question with no tool call still goes through the supervisor: decompose + answer = 2."""
    per = by_worker(tools, workers)
    if not per:
        return 2
    return 2 + sum((0 if lean else 1) + n + 1 for n in per.values())


def hand_offs(tools: list[str], workers: dict[str, str]) -> int:
    """Notebook 1, exercise 3: a dispatch and a return per active worker + the final synthesis. Single agent: 0."""
    return 2 * len(by_worker(tools, workers)) + 1 if tools else 0


def critical_path_calls(tools: list[str], workers: dict[str, str], lean: bool = False) -> int:
    """Best case for multi-agent latency: the workers run in parallel, so only the slowest worker counts."""
    per = by_worker(tools, workers)
    if not per:
        return 2
    return 2 + max((0 if lean else 1) + n + 1 for n in per.values())


# ─── the rows ───────────────────────────────────────────────────────────────────────────────────────────
@dataclass
class Q:
    set: str
    id: str
    tools: list
    planned: bool
    cost_usd: float
    latency_s: float


def load_rows(rows_dir: Path = ROWS) -> list[Q]:
    out: list[Q] = []
    kpi5 = json.loads((rows_dir / "m3-graph-kpi5.agent.json").read_text())
    for r in kpi5 if isinstance(kpi5, list) else kpi5["rows"]:
        out.append(Q("KPI-5 (M3)", r["id"], [t["tool"] for t in r.get("trace", [])], False,
                     r["cost_usd"], r["latency_s"]))
    plan = json.loads((rows_dir / "w17-plan.plan.json").read_text())
    for mode, label in (("off", "multi-step, plan off (W17)"), ("always", "multi-step, plan always (W17)")):
        for r in plan.get(mode, []):
            out.append(Q(label, r["id"], list(r["tools"]), bool(r["planned"]), r["cost_usd"], r["latency_s"]))
    return out


HEADLINE = "distinct questions: KPI-5 + multi-step, plan off"


def headline(qs: list[Q]) -> list[Q]:
    """Each question once: the KPI-5 set + the multi-step set with planning off. Plan-always re-runs the same six
    questions with an extra plan call, so it is reported on its own row, not pooled."""
    return [q for q in qs if "plan always" not in q.set]


def summarise(qs: list[Q], workers: dict[str, str]) -> dict:
    s = sum(single_calls(q.tools, q.planned) for q in qs)
    m = sum(multi_calls(q.tools, workers) for q in qs)
    lean = sum(multi_calls(q.tools, workers, lean=True) for q in qs)
    cost = sum(q.cost_usd for q in qs)
    lat = sum(q.latency_s for q in qs)
    per_call = cost / s
    sec_per_call = lat / s
    crit = sum(critical_path_calls(q.tools, workers, lean=True) for q in qs)
    return {"n": len(qs), "single": s, "multi": m, "lean": lean, "x": m / s, "x_lean": lean / s,
            "usd_per_call": per_call, "usd_single": cost / len(qs),
            "usd_multi": m * per_call / len(qs), "usd_lean": lean * per_call / len(qs),
            "sec_per_call": sec_per_call, "lat_single": lat / len(qs),
            "lat_multi_seq": lean * sec_per_call / len(qs), "lat_multi_par": crit * sec_per_call / len(qs),
            "hand_offs": sum(hand_offs(q.tools, workers) for q in qs) / len(qs),
            "workers_per_q": statistics.mean(len(by_worker(q.tools, workers)) for q in qs)}


def complexity(workers: dict[str, str]) -> dict:
    n = len(set(workers.values()))
    return {"agents": n + 1, "prompts": n + 1, "message_paths": 2 * n, "tool_lists": n}


def report(qs: list[Q]) -> str:
    sets = list(dict.fromkeys(q.set for q in qs))
    lines = [f"# W19 — single agent vs supervisor + workers, on the capstone's own traces ({date.today().isoformat()})",
             "",
             "`python -m scripts.multiagent_compare` · $0 (stored rows, no model calls) · method: W19 Notebook 1's call "
             "count, with each tool sent to the worker that owns it (design: `docs/wk19-multi-agent-design.md`).",
             "",
             "- **Single agent (built):** calls = tool calls + 1 answer (+ 1 plan when it planned). Measured traces.",
             "- **Supervisor + 3 workers (paper):** documents (search_documents) · data (query_sql, calculate) · "
             "outreach (search_web, send_answer_email). Calls = 1 decompose + per active worker (1 plan + its tool "
             "calls + 1 return) + 1 synthesise. *Lean* drops the worker's separate plan call.",
             "- **$/call and s/call** are measured on the same rows (single agent), then applied to both designs, "
             "as the template asks.",
             ""]
    for label, workers in (("Supervisor + 3 workers", WORKERS_3), ("Supervisor + 2 workers", WORKERS_2)):
        lines += [f"## {label}", "",
                  "| Set | n | Single calls/q | Multi calls/q (lean – full) | Multiplier | $/q single | $/q multi "
                  "(lean – full) | Hand-offs/q | Workers used/q |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for st in [*sets, "all"]:
            sub = headline(qs) if st == "all" else [q for q in qs if q.set == st]
            r = summarise(sub, workers)
            name = f"**{HEADLINE} ({len(sub)})**" if st == "all" else st
            lines.append(f"| {name} | {r['n']} | {r['single'] / r['n']:.2f} | {r['lean'] / r['n']:.2f} – "
                         f"{r['multi'] / r['n']:.2f} | **{r['x_lean']:.1f}–{r['x']:.1f}×** | ${r['usd_single']:.5f} | "
                         f"${r['usd_lean']:.5f} – ${r['usd_multi']:.5f} | {r['hand_offs']:.1f} | "
                         f"{r['workers_per_q']:.2f} |")
        c = complexity(workers)
        lines += ["", f"Complexity: {c['agents']} agents · {c['prompts']} prompts · {c['message_paths']} message paths "
                      f"(dispatch + return per worker) · {c['tool_lists']} tool lists (single agent: 1 · 1 · 0 · 1).", ""]

    allr = summarise(headline(qs), WORKERS_3)
    lines += [f"## Latency proxy (3 workers, lean; {HEADLINE})", "",
              f"Measured: {allr['sec_per_call']:.2f} s per single-agent call (wall time / calls, tool time included).",
              "",
              "| | s per question |",
              "|---|---|",
              f"| Single agent (measured mean) | {allr['lat_single']:.1f} |",
              f"| Multi-agent, workers one after another | {allr['lat_multi_seq']:.1f} |",
              f"| Multi-agent, workers in parallel (best case) | {allr['lat_multi_par']:.1f} |",
              "",
              "Even with the workers in parallel, the supervisor's decompose and synthesise calls sit on the critical "
              "path, and these questions rarely need more than one worker.",
              "",
              "## Per question (3 workers)", "",
              "| Set | id | Tools (in order) | Planned | Single | Multi (lean – full) | Workers | Hand-offs |",
              "|---|---|---|---|---|---|---|---|"]
    for q in qs:
        lines.append(f"| {q.set} | {q.id} | {', '.join(q.tools) or '—'} | {'yes' if q.planned else 'no'} | "
                     f"{single_calls(q.tools, q.planned)} | {multi_calls(q.tools, WORKERS_3, lean=True)} – "
                     f"{multi_calls(q.tools, WORKERS_3)} | {', '.join(by_worker(q.tools, WORKERS_3)) or '—'} | "
                     f"{hand_offs(q.tools, WORKERS_3)} |")
    lines += ["", "Limits: the multi-agent numbers are a model, not a run (the design is paper only, as the lab asks). "
                  "Worker prompts would be shorter than the single agent's (fewer tools each), and the supervisor's "
                  "synthesis prompt longer; the same measured $/call is applied to both, per the template.", ""]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--print", action="store_true", help="print only, do not write the report")
    a = ap.parse_args()
    text = report(load_rows())
    print(text)
    if not a.print:
        OUT.write_text(text)
        print(f"\nwrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
