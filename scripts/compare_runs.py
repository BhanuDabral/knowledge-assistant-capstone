"""scripts/compare_runs.py — paired, per-question comparison of two conditions from eval_results (DR #2).

DR #2 asked for paired question outcomes and run variability instead of pooled averages alone. This reads the
stored rows in data/answers.db (no API calls, no cost) and prints Markdown you can paste into a doc:

  1. per-run summary with every n stated: task success, faithfulness (all / answerable), recall, precision,
     cold latency p50 / p95 (nearest-rank), cost per query
  2. per-question task success, one column per run, and how the question moved from A to B
  3. run variability: questions whose outcome differs between repeats of the SAME condition
  4. an exact two-sided sign test on the questions whose mean outcome changed: a small-sample check, not proof.
     Repeat runs reuse the same questions, so they are not independent samples; questions are the unit.

Usage:
    python scripts/compare_runs.py --a wk11-live-1,wk11-live-2 --b wk12-k5-1,wk12-k5-2
    python scripts/compare_runs.py --a wk11-live-1 --b wk12-k5-1 --name-a "k = 3" --name-b "k = 5"
"""
import argparse
import math
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.eval.golden import load_golden
from src.eval.rag_metrics import nearest_rank

COLS = ("golden_id", "task_success", "faithfulness", "context_recall", "context_precision", "latency_ms",
        "cost_usd", "cache_hit", "accuracy")


def load_runs(db: Path, labels: list[str]) -> dict[str, dict[str, dict]]:
    """{label: {golden_id: row}}. Fails loudly on a label with no rows."""
    conn = sqlite3.connect(db)
    try:
        out = {}
        have = {r[1] for r in conn.execute("PRAGMA table_info(eval_results)")}
        select = ", ".join(c if c in have else f"NULL AS {c}" for c in COLS)      # a column an older DB lacks reads as empty
        for label in labels:
            rows = conn.execute(f"SELECT {select} FROM eval_results WHERE run_label = ?", (label,)).fetchall()
            if not rows:
                raise SystemExit(f"no eval_results rows for run_label {label!r} in {db}")
            out[label] = {r[0]: dict(zip(COLS, r)) for r in rows}
        return out
    finally:
        conn.close()


def _mean(values: list) -> tuple[float | None, int]:
    vals = [v for v in values if v is not None]
    return (sum(vals) / len(vals) if vals else None), len(vals)


def summarise(run: dict[str, dict], unanswerable: frozenset[str]) -> dict:
    rows = list(run.values())
    ans = [r for r in rows if r["golden_id"] not in unanswerable]
    cold = [r["latency_ms"] / 1000 for r in rows if not r["cache_hit"]]
    return {
        "n": len(rows),
        "task_success": (sum(r["task_success"] or 0 for r in rows), sum(r["task_success"] is not None for r in rows)),
        "faith_all": _mean([r["faithfulness"] for r in rows]),
        "faith_ans": _mean([r["faithfulness"] for r in ans]),
        "recall_ans": _mean([r["context_recall"] for r in ans]),
        "precision_ans": _mean([r["context_precision"] for r in ans]),
        "p50": nearest_rank(cold, 50), "p95": nearest_rank(cold, 95), "n_cold": len(cold),
        "cost": _mean([r["cost_usd"] for r in rows])[0],
        "accuracy": _mean([r.get("accuracy") for r in rows]),
    }


def sign_test(up: int, down: int) -> float:
    """Exact two-sided binomial sign test, p = 0.5, ties dropped."""
    n = up + down
    if n == 0:
        return 1.0
    k = min(up, down)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def paired(runs: dict[str, dict[str, dict]], a: list[str], b: list[str]) -> list[dict]:
    """One row per question present in every run: outcomes per run, means per condition, movement A → B."""
    ids = sorted(set.intersection(*(set(runs[l]) for l in a + b)))
    out = []
    for gid in ids:
        oa = [runs[l][gid]["task_success"] for l in a]
        ob = [runs[l][gid]["task_success"] for l in b]
        ma, mb = sum(x or 0 for x in oa) / len(oa), sum(x or 0 for x in ob) / len(ob)
        move = "gained" if mb > ma else "lost" if mb < ma else ("both succeed" if ma == 1 else
                                                               "both fail" if ma == 0 else "same (mixed)")
        out.append({"id": gid, "a": oa, "b": ob, "mean_a": ma, "mean_b": mb, "move": move,
                    "unstable_a": len(set(oa)) > 1, "unstable_b": len(set(ob)) > 1})
    return out


def _f(x, nd=3):
    return "—" if x is None else f"{x:.{nd}f}"


def render(runs, a, b, name_a, name_b, unanswerable) -> str:
    lines = []
    sums = {l: summarise(runs[l], unanswerable) for l in a + b}
    n_ans = len({g for l in a + b for g in runs[l]} - unanswerable)
    lines += [f"## Per-run summary ({name_a}: {', '.join(a)} · {name_b}: {', '.join(b)})", "",
              "| Run | Condition | Task success | Faithfulness (all) | Faithfulness (answerable) | Recall (answerable) "
              "| Precision (answerable) | Latency p50 / p95 (cold) | Cost / query |",
              "|---|---|---|---|---|---|---|---|---|"]
    for l in a + b:
        s = sums[l]
        cond = name_a if l in a else name_b
        lines.append(f"| {l} | {cond} | {s['task_success'][0]}/{s['task_success'][1]} "
                     f"| {_f(s['faith_all'][0])} (n = {s['faith_all'][1]}) | {_f(s['faith_ans'][0])} (n = {s['faith_ans'][1]}) "
                     f"| {_f(s['recall_ans'][0])} (n = {s['recall_ans'][1]}) | {_f(s['precision_ans'][0])} (n = {s['precision_ans'][1]}) "
                     f"| {_f(s['p50'], 2)} / {_f(s['p95'], 2)} s (n = {s['n_cold']}) | ${_f(s['cost'], 6)} |")
    pa = (sum(sums[l]["task_success"][0] for l in a), sum(sums[l]["task_success"][1] for l in a))
    pb = (sum(sums[l]["task_success"][0] for l in b), sum(sums[l]["task_success"][1] for l in b))
    pp = 100 * (pb[0] / pb[1] - pa[0] / pa[1]) if pa[1] and pb[1] else None
    lines += ["", f"Pooled task success: {name_a} {pa[0]}/{pa[1]} → {name_b} {pb[0]}/{pb[1]} "
              f"({'—' if pp is None else f'{pp:+.1f} pp'}). Unanswerable (edge) excluded from 'answerable': "
              f"{', '.join(sorted(unanswerable)) or 'none'} (answerable n = {n_ans})."]

    acc = {name: _mean([sums[l]["accuracy"][0] for l in labels])[0] for name, labels in ((name_a, a), (name_b, b))}
    if None not in acc.values():
        lines += ["", "Judge accuracy (1-4, mean over all questions): "
                  + " · ".join(f"{l} {_f(sums[l]['accuracy'][0], 2)}" for l in a + b)
                  + f". Mean of runs: {name_a} {_f(acc[name_a], 2)} → {name_b} {_f(acc[name_b], 2)} "
                  f"({acc[name_b] - acc[name_a]:+.2f})."]

    rows = paired(runs, a, b)
    broken = [r["id"] for r in rows if r["mean_a"] == 1 and r["mean_b"] == 0]
    hdr = " | ".join(a + b)
    lines += ["", "## Per-question task success (1 = success)", "",
              f"| Question | {hdr} | {name_a} mean | {name_b} mean | Movement |",
              "|---|" + "---|" * (len(a) + len(b)) + "---|---|---|"]
    for r in rows:
        cells = " | ".join("—" if x is None else str(x) for x in r["a"] + r["b"])
        flag = " ⚠ unanswerable" if r["id"] in unanswerable else ""
        lines.append(f"| {r['id']}{flag} | {cells} | {r['mean_a']:.2f} | {r['mean_b']:.2f} | {r['move']} |")

    by = {m: [r["id"] for r in rows if r["move"] == m] for m in ("gained", "lost", "both succeed", "both fail",
                                                                   "same (mixed)")}
    up, down = len(by["gained"]), len(by["lost"])
    lines += ["", "## Movement", "",
              f"- Gained under {name_b}: {up} ({', '.join(by['gained']) or 'none'})",
              f"- Lost under {name_b}: {down} ({', '.join(by['lost']) or 'none'})",
              f"- Got worse in every run (all {name_a} runs succeed, all {name_b} runs fail): {len(broken)} "
              f"({', '.join(broken) or 'none'})",
              f"- Succeed in every run: {len(by['both succeed'])} ({', '.join(by['both succeed']) or 'none'})",
              f"- Fail in every run: {len(by['both fail'])} ({', '.join(by['both fail']) or 'none'})",
              f"- Same mean, mixed outcomes: {len(by['same (mixed)'])} ({', '.join(by['same (mixed)']) or 'none'})",
              "", "## Run variability (same condition, different outcome)", ""]
    for name, labels, key in ((name_a, a, "unstable_a"), (name_b, b, "unstable_b")):
        if len(labels) < 2:
            lines.append(f"- {name}: one run only, variability not measurable")
        else:
            ids = [r["id"] for r in rows if r[key]]
            lines.append(f"- {name}: {len(ids)} of {len(rows)} questions flip between repeats ({', '.join(ids) or 'none'})")
    lines += ["", f"Sign test on questions whose mean changed ({up} up, {down} down): two-sided p = "
              f"{sign_test(up, down):.2f}. Questions are the unit; repeats of a condition are not independent "
              "samples. A small-sample check, not proof of a difference or of no difference."]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--a", required=True, help="comma-separated run labels for condition A (the baseline)")
    p.add_argument("--b", required=True, help="comma-separated run labels for condition B (the candidate)")
    p.add_argument("--name-a", default="A")
    p.add_argument("--name-b", default="B")
    p.add_argument("--db", type=Path, default=ROOT / "data" / "answers.db")
    p.add_argument("--golden", type=Path, default=ROOT / "data" / "golden_set.jsonl")
    args = p.parse_args(argv)
    a, b = [x.strip() for x in args.a.split(",") if x.strip()], [x.strip() for x in args.b.split(",") if x.strip()]
    unanswerable = frozenset(e.id for e in load_golden(args.golden) if e.bucket == "edge")
    print(render(load_runs(args.db, a + b), a, b, args.name_a, args.name_b, unanswerable), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
