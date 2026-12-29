"""src/eval/kpi.py — W11: the 8-KPI dashboard from scored rows (the course's kpi.py, on the capstone).

    1 Task success rate      W5 judge: accuracy >= 3 AND groundedness >= 3 (live) · grounded AND relevant (offline)
    2 Grounded response rate RAGAS faithfulness (claim level: supported claims / claims, averaged)
    3 Hallucination rate     1 - faithfulness = UNSUPPORTED-CLAIM DENSITY, a claim-level proxy. The share of
                             answers containing any unsupported claim is higher; report it as the proxy it is.
    4 Retrieval hit rate     RAGAS context precision
    5 Tool success rate      N/A until W13 (no tools yet)
    6 Cost per query         mean candidate cost (chat + query embedding), USD
    7 Latency p50 / p95      rag_answer wall time, nearest rank
    8 Escalation rate        N/A until W17 (no human-in-the-loop yet)

Extensions (W11): kb_version, eval mode, cache hit rate and cache-hit vs cache-miss task success.

Capstone changes from the course's version, and why:
  • Scores are computed BEFORE this step (live RAGAS runs in the separate eval venv), so
    compute_kpis takes the metric results and the per-row task success as inputs.
  • A run that mixes kb_versions is refused (ValueError): one number must describe one KB.
  • Aggregates are also given over the 18 ANSWERABLE entries: on g019/g020 the right answer is a
    decline, which RAGAS's claim-based metrics read poorly (a decline has no supported claims).
"""
from __future__ import annotations

import math

from src.eval.ragas_metrics import MetricResult

TOOL_SUCCESS_NA = "N/A (W13 — no tools yet)"
ESCALATION_NA = "N/A (W17 — no HITL yet)"
OFFLINE_GROUNDED_BAR = 0.65          # course: just above the seeded hallucination's faithfulness
OFFLINE_RELEVANT_BAR = 0.40


def nearest_rank(values: list[float], p: float) -> float:
    """Nearest-rank percentile, p in 0..100 (the capstone's convention since W6)."""
    if not values:
        return 0.0
    s = sorted(values)
    return float(s[max(0, math.ceil(p / 100 * len(s)) - 1)])


def offline_task_success(rows: list[dict], metrics: dict[str, MetricResult]) -> dict[str, bool]:
    faith, rel = metrics["faithfulness"].per_row, metrics["answer_relevance"].per_row
    return {r["id"]: (faith.get(r["id"]) or 0) >= OFFLINE_GROUNDED_BAR
            and (rel.get(r["id"]) or 0) >= OFFLINE_RELEVANT_BAR for r in rows}


def judge_task_success(accuracy: int, groundedness: int) -> bool:
    """KPI #1 rule (course + ADR): format never rescues a wrong or ungrounded answer."""
    return accuracy >= 3 and groundedness >= 3


def _rate(flags: dict[str, bool]) -> float | None:
    return round(sum(flags.values()) / len(flags), 4) if flags else None


def _mean_over(m: MetricResult, ids: set[str]) -> float:
    vals = [v for k, v in m.per_row.items() if k in ids and v is not None]
    return round(sum(vals) / len(vals), 4) if vals else float("nan")


def single_kb_version(rows: list[dict]) -> str:
    versions = sorted({r.get("kb_version", "unknown") for r in rows})
    if len(versions) != 1:
        raise ValueError(f"rows span {len(versions)} kb_versions {versions}: re-run against ONE kb_version "
                         f"(never aggregate across KB states)")
    return versions[0]


def compute_kpis(rows: list[dict], metrics: dict[str, MetricResult], success: dict[str, bool]) -> dict:
    """{'kpis', 'extras', 'answerable'} for the report, the snapshot and the KPI tests."""
    kb = single_kb_version(rows)
    faith, cprec = metrics["faithfulness"], metrics["context_precision"]
    costs = [r["cost_usd"] for r in rows]
    lats = [float(r["latency_ms"]) for r in rows]
    hits = [r["id"] for r in rows if r.get("cache_hit")]
    misses = [r["id"] for r in rows if not r.get("cache_hit")]
    kpis = {
        "1_task_success_rate": _rate(success),
        "2_grounded_response_rate": faith.aggregate,
        "3_hallucination_rate": round(1.0 - faith.aggregate, 4),
        "4_retrieval_hit_rate": cprec.aggregate,
        "5_tool_success_rate": TOOL_SUCCESS_NA,
        "6_cost_per_query_usd": round(sum(costs) / len(costs), 6) if costs else 0.0,
        "7_latency_p50_ms": nearest_rank(lats, 50),
        "7_latency_p95_ms": nearest_rank(lats, 95),
        "8_escalation_rate": ESCALATION_NA,
    }
    if any("tool_steps" in r for r in rows):          # W20: an /agent run (src/eval/harness.agent_rows)
        steps = [st for r in rows for st in r.get("tool_steps", [])]
        kpis["5_tool_success_rate"] = round(sum(st["status"] == "ok" for st in steps) / len(steps), 4) if steps else 0.0
        kpis["8_escalation_rate"] = round(sum(bool(r.get("escalated")) for r in rows) / len(rows), 4) if rows else 0.0
    extras = {
        "kb_version": kb, "eval_mode": faith.mode, "n": len(rows),
        "cache_hit_rate": round(len(hits) / len(rows), 4) if rows else 0.0,
        "cache_hit_accuracy": _rate({i: success[i] for i in hits}),
        "cache_miss_accuracy": _rate({i: success[i] for i in misses}),
        "n_cache_hits": len(hits),
        "failed_judge_rows": {name: m.n_failed for name, m in metrics.items() if m.n_failed},
    }
    answerable = {r["id"] for r in rows if r.get("bucket") != "edge"}
    answerable_view = {name: _mean_over(m, answerable) for name, m in metrics.items()}
    answerable_view["task_success_rate"] = _rate({i: success[i] for i in answerable})
    answerable_view["n"] = len(answerable)
    return {"kpis": kpis, "extras": extras, "answerable": answerable_view}


def reportable_count(kpis: dict) -> tuple[int, int]:
    """(numeric KPI rows, N/A KPI rows) over KPIs 1-8; latency's two keys count once."""
    na = sum(1 for v in kpis.values() if isinstance(v, str) and v.startswith("N/A"))
    distinct = {k.split("_", 1)[0] for k in kpis}
    return len(distinct) - na, na
