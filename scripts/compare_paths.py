"""scripts/compare_paths.py — W20: the paired comparison of two agent paths, judged by docs/kpi/wk20-rules.md.

Reads the scored, judged rows files of two runs per path (data/eval_rows/<label>.json, written by
scripts/run_ragas_eval.py rows → score → report) and checks rules B1–B5 exactly as written before the runs:

  B1  answer quality: mean judge accuracy +0.25, or task success +2 questions (18 answerable, mean of 2 runs);
      and paired regressions ≤ 1 (succeeds in both base runs, fails in both new runs)
  B2  ≤ 1 escalate_to_human call on the 18 answerable questions, in each new run
  B3  faithfulness on answered rows: new ≥ base − 0.05
  B4  cost per query and p95 latency: new ≤ 1.5 × base
  B5  tool execution success ≥ 0.95 in each new run, and 0 blocked calls (a benign set)

    .venv/bin/python scripts/compare_paths.py --base wk20-agent-base-1 wk20-agent-base-2 \\
        --new wk20-better-tools-1 wk20-better-tools-2 [--write docs/eval/runs/wk20-paths-compare.md]

No model calls, no cost. The output holds ids, numbers and tool names only (no corpus text, no answers).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.eval.kpi import nearest_rank  # noqa: E402

ACC_DELTA, SUCCESS_DELTA, MAX_REGRESSIONS = 0.25, 2.0, 1
MAX_ANSWERABLE_ESCALATIONS, FAITH_MARGIN, COST_RATIO, P95_RATIO, MIN_TOOL_OK = 1, 0.05, 1.5, 1.5, 0.95


def answerable(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r.get("bucket") != "edge"]


def run_stats(rows: list[dict]) -> dict:
    """The numbers one run contributes to the rules."""
    ans = answerable(rows)
    steps = [st for r in rows for st in r.get("tool_steps", [])]
    faith = [r["scores"]["faithfulness"] for r in rows
             if not r.get("declined") and (r.get("scores") or {}).get("faithfulness") is not None]
    acc = [r["accuracy"] for r in ans if r.get("accuracy") is not None]
    return {
        "n": len(rows), "n_answerable": len(ans),
        "accuracy": sum(acc) / len(acc) if acc else float("nan"),
        "successes": sum(bool(r.get("task_success")) for r in ans),
        "task_success_all": sum(bool(r.get("task_success")) for r in rows),
        "faithfulness": sum(faith) / len(faith) if faith else float("nan"),
        "cost": sum(r["cost_usd"] for r in rows) / len(rows),
        "p50_ms": nearest_rank([float(r["latency_ms"]) for r in rows], 50),
        "p95_ms": nearest_rank([float(r["latency_ms"]) for r in rows], 95),
        "tool_ok": sum(st["status"] == "ok" for st in steps) / len(steps) if steps else 1.0,
        "blocked": sum(st["status"] == "blocked" for st in steps),
        "calls_per_q": len(steps) / len(rows),
        "context_calls": sum(st["tool"] == "get_passage_context" for st in steps),
        "escalations_answerable": sum(bool(r.get("escalated")) for r in ans),
        "escalated_ids": [r["id"] for r in rows if r.get("escalated")],
        "declined_ids": [r["id"] for r in rows if r.get("declined")],
        "stopped_ids": [r["id"] for r in rows if r.get("stop_reason") not in (None, "final")],
    }


def mean(xs: list[float]) -> float:
    return sum(xs) / len(xs)


def paired(base_runs: list[list[dict]], new_runs: list[list[dict]]) -> dict:
    """Per answerable question: success in every run of a path. fixed = fails in all base runs and succeeds in all
    new runs; broken = the reverse. A question the runs of one path disagree on is 'unstable' (neither)."""
    def by_id(runs):
        return [{r["id"]: bool(r.get("task_success")) for r in answerable(run)} for run in runs]
    b, n = by_id(base_runs), by_id(new_runs)
    ids = sorted(set.intersection(*(set(d) for d in b + n)))
    out = {"fixed": [], "broken": [], "both_pass": [], "both_fail": [], "unstable": []}
    for q in ids:
        bs, ns = {d[q] for d in b}, {d[q] for d in n}
        if len(bs) > 1 or len(ns) > 1:
            out["unstable"].append(q)
        elif bs == {False} and ns == {True}:
            out["fixed"].append(q)
        elif bs == {True} and ns == {False}:
            out["broken"].append(q)
        elif bs == ns == {True}:
            out["both_pass"].append(q)
        else:
            out["both_fail"].append(q)
    return out


def judge_rules(base: list[dict], new: list[dict], pairs: dict) -> list[dict]:
    """B1–B5 → [{rule, value, pass}], from per-run stats of both paths."""
    acc_d = mean([s["accuracy"] for s in new]) - mean([s["accuracy"] for s in base])
    suc_d = mean([s["successes"] for s in new]) - mean([s["successes"] for s in base])
    faith_b, faith_n = mean([s["faithfulness"] for s in base]), mean([s["faithfulness"] for s in new])
    cost_b, cost_n = mean([s["cost"] for s in base]), mean([s["cost"] for s in new])
    p95_b, p95_n = mean([s["p95_ms"] for s in base]), mean([s["p95_ms"] for s in new])
    reg = len(pairs["broken"])
    return [
        {"rule": "B1", "value": f"accuracy {acc_d:+.2f} · task success {suc_d:+.1f} questions · paired regressions {reg}",
         "pass": (acc_d >= ACC_DELTA or suc_d >= SUCCESS_DELTA) and reg <= MAX_REGRESSIONS},
        {"rule": "B2", "value": "escalations on answerable per run: " + ", ".join(str(s["escalations_answerable"]) for s in new),
         "pass": all(s["escalations_answerable"] <= MAX_ANSWERABLE_ESCALATIONS for s in new)},
        {"rule": "B3", "value": f"faithfulness {faith_b:.3f} → {faith_n:.3f} ({faith_n - faith_b:+.3f})",
         "pass": faith_n >= faith_b - FAITH_MARGIN},
        {"rule": "B4", "value": f"cost ${cost_b:.6f} → ${cost_n:.6f} (×{cost_n / cost_b:.2f}) · p95 {p95_b / 1000:.1f} s → "
                                f"{p95_n / 1000:.1f} s (×{p95_n / p95_b:.2f})",
         "pass": cost_n <= COST_RATIO * cost_b and p95_n <= P95_RATIO * p95_b},
        {"rule": "B5", "value": "tool ok per run: " + ", ".join(f"{s['tool_ok']:.3f}" for s in new)
                                + " · blocked: " + ", ".join(str(s["blocked"]) for s in new),
         "pass": all(s["tool_ok"] >= MIN_TOOL_OK and s["blocked"] == 0 for s in new)},
    ]


def decision(rules: list[dict]) -> str:
    ok = {r["rule"]: r["pass"] for r in rules}
    if all(ok.values()):
        return "all five pass → PIPELINE_AGENT_TOOLS defaults to better"
    if all(ok[k] for k in ("B2", "B3", "B4", "B5")):
        return "B2–B5 pass, B1 fails → the default stays base; the tools ship behind the flag"
    return "a safety/cost rule failed (" + ", ".join(k for k, v in ok.items() if not v and k != "B1") + \
           ") → the default stays base; a fix and re-run are a new decision"


def _f(v, fmt="{:.3f}") -> str:
    return "—" if v is None or (isinstance(v, float) and math.isnan(v)) else fmt.format(v)


def render(base_labels, new_labels, base, new, pairs, rules) -> str:
    cols = list(zip(base_labels, base)) + list(zip(new_labels, new))
    head = "| Measure | " + " | ".join(f"`{l}`" for l, _ in cols) + " |\n|---|" + "---|" * len(cols) + "\n"
    rows = [("Judge accuracy (18 answerable)", "accuracy", "{:.2f}"),
            ("Task success (18 answerable)", "successes", "{}/18"),
            ("Task success (all 20)", "task_success_all", "{}/20"),
            ("Faithfulness (answered rows)", "faithfulness", "{:.3f}"),
            ("Cost / query", "cost", "${:.6f}"),
            ("Latency p50 / p95 (s)", None, None),
            ("Tool calls / question", "calls_per_q", "{:.2f}"),
            ("get_passage_context calls", "context_calls", "{}"),
            ("Tool execution success", "tool_ok", "{:.3f}"),
            ("Escalations on answerable", "escalations_answerable", "{}")]
    lines = [head]
    for name, key, fmt in rows:
        if key is None:
            lines.append(f"| {name} | " + " | ".join(f"{s['p50_ms'] / 1000:.1f} / {s['p95_ms'] / 1000:.1f}" for _, s in cols) + " |\n")
        else:
            lines.append(f"| {name} | " + " | ".join(_f(s[key], fmt) for _, s in cols) + " |\n")
    lines.append("| Escalated (ids) | " + " | ".join(", ".join(s["escalated_ids"]) or "none" for _, s in cols) + " |\n")
    lines.append("| Declined (ids) | " + " | ".join(", ".join(s["declined_ids"]) or "none" for _, s in cols) + " |\n")
    lines.append("| Stopped early (ids) | " + " | ".join(", ".join(s["stopped_ids"]) or "none" for _, s in cols) + " |\n")
    out = ["# W20 paired comparison: `single_agent_w18` vs `better_tools_single_agent`\n\n",
           "Rules: [docs/kpi/wk20-rules.md](../../kpi/wk20-rules.md), written before these runs. Produced by "
           "`scripts/compare_paths.py` from the scored rows; no model calls.\n\n## Per run\n\n", *lines,
           "\n## Paired, per question (18 answerable; a path counts only when both its runs agree)\n\n",
           f"- fixed (fail ×2 base → pass ×2 better): {', '.join(pairs['fixed']) or 'none'}\n",
           f"- broken (pass ×2 base → fail ×2 better): {', '.join(pairs['broken']) or 'none'}\n",
           f"- pass on both paths: {', '.join(pairs['both_pass']) or 'none'}\n",
           f"- fail on both paths: {', '.join(pairs['both_fail']) or 'none'}\n",
           f"- unstable (the two runs of one path disagree): {', '.join(pairs['unstable']) or 'none'}\n",
           "\n## Rules\n\n| Rule | Value | Pass |\n|---|---|---|\n"]
    out += [f"| {r['rule']} | {r['value']} | {'✓' if r['pass'] else '✗'} |\n" for r in rules]
    out.append(f"\n**Decision (fixed in the rules):** {decision(rules)}.\n")
    return "".join(out)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--base", nargs=2, required=True)
    p.add_argument("--new", nargs=2, required=True)
    p.add_argument("--write", type=Path)
    a = p.parse_args(argv)
    from scripts.run_ragas_eval import load_run
    base_rows = [load_run(l)["rows"] for l in a.base]
    new_rows = [load_run(l)["rows"] for l in a.new]
    base, new = [run_stats(r) for r in base_rows], [run_stats(r) for r in new_rows]
    pairs = paired(base_rows, new_rows)
    rules = judge_rules(base, new, pairs)
    text = render(a.base, a.new, base, new, pairs, rules)
    print(text)
    if a.write:
        a.write.write_text(text, encoding="utf-8")
        print(f"wrote {a.write}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
