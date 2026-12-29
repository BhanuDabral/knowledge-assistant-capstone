"""src/eval/ragas_metrics.py — W11: the four RAG metrics, two ways to run.

    faithfulness        is the answer supported by the retrieved context?     (reads on GENERATION)
    answer_relevance    does the answer address the question?                  (reads on GENERATION)
    context_precision   are the top-K retrieved chunks the right ones?         (reads on RETRIEVAL)
    context_recall      did retrieval bring back everything the answer needs? (reads on RETRIEVAL)

A row is {"id", "question", "answer", "contexts": [str, ...], "ground_truth", ...}; every function
returns MetricResult(s) with per-row scores, an aggregate and the MODE they were computed in.

OFFLINE  ("offline-proxy"): deterministic token-overlap proxies, verbatim from the W11 course
         package. No packages, no key, no cost: what the pytest suite runs on every commit. They
         prove the wiring; they are NOT RAGAS numbers, and every result says so.
LIVE     ("live"): real RAGAS, scored by an LLM judge. Runs only in the separate eval venv
         (requirements-eval.txt), because ragas pulls in langchain + its own openai and must not
         touch the app's venv. scripts/run_ragas_eval.py `score` is the entry point.

Capstone changes from the course's version, and why:
  • Targets ragas 0.4.x (the course code targets 0.1.x): EvaluationDataset with the 0.4 column
    names (user_input, response, retrieved_contexts, reference), an explicit judge LLM and
    embeddings, and all four metrics in ONE evaluate() call instead of four.
  • Judge = gpt-4o, embeddings = text-embedding-3-small: the capstone's rule since W5 is that the
    judge is stronger than the answering model (gpt-4o-mini). Both are recorded with the scores.
  • RAGAS returns NaN when a judge call fails to parse. Those rows are counted (n_failed) and left
    out of the aggregate, never silently scored 0 or 1.
  • This module imports only the standard library at the top, so both venvs can import it.
  • W20: each RAGAS job (one row x one metric) gets RAGAS_JOB_TIMEOUT_S instead of RAGAS's 180 s default.
    Context precision makes one judge call per passage, so an agent row with 13 passages ran past 180 s
    (g004, both better-tools runs) and came back NaN. metrics= scores a subset, for `score --missing`.
"""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field

METRIC_NAMES = ("faithfulness", "answer_relevance", "context_precision", "context_recall")
LAYER = {"faithfulness": "generation", "answer_relevance": "generation",
         "context_precision": "retrieval", "context_recall": "retrieval"}
LIVE_JUDGE_MODEL = "gpt-4o"
LIVE_EMBED_MODEL = "text-embedding-3-small"
# USD per token, for RAGAS's own cost estimate of the judge calls (src/pipeline/cost.py rates)
_JUDGE_RATES = {"gpt-4o": (2.50e-6, 10.00e-6), "gpt-4o-mini": (0.15e-6, 0.60e-6)}
# W20: per-JOB limit (a job = one row x one metric; context precision = one judge call per passage, run in
# turn). RAGAS's default is 180 s; 600 s covers a 13-passage agent row with room for rate-limit retries.
# The per-CALL limit (ChatOpenAI timeout) stays 120 s: a single call that slow is a hang, not a long row.
RAGAS_JOB_TIMEOUT_S = 600
JUDGE_CALL_TIMEOUT_S = 120


# ─── Result container ────────────────────────────────────────────────────────
@dataclass
class MetricResult:
    """One metric's outcome across all rows."""

    name: str
    mode: str                                    # "live" or "offline-proxy"
    aggregate: float                             # mean over scored rows, 0..1
    per_row: dict[str, float | None] = field(default_factory=dict)   # id -> score (None = judge failed)

    @property
    def n_failed(self) -> int:
        return sum(v is None for v in self.per_row.values())

    def __str__(self) -> str:
        failed = f", {self.n_failed} failed" if self.n_failed else ""
        return f"{self.name}={self.aggregate:.3f} ({self.mode}, n={len(self.per_row)}{failed})"


def _aggregate(per_row: dict[str, float | None]) -> float:
    """Mean over the rows that were scored. NaN when none were: never a fake 0.0 (seen in the W11
    probe, when every answer_relevance judge call failed with 429 'no credits')."""
    scored = [v for v in per_row.values() if v is not None]
    return round(sum(scored) / len(scored), 4) if scored else float("nan")


# ─── Mode detection ──────────────────────────────────────────────────────────
def offline_mode() -> bool:
    """Offline if forced (EVAL_OFFLINE=1), or if ragas / an API key is unavailable."""
    if os.getenv("EVAL_OFFLINE", "").strip().lower() in {"1", "true", "yes"}:
        return True
    if not os.getenv("OPENAI_API_KEY"):
        return True
    try:
        import ragas  # noqa: F401
    except Exception:
        return True
    return False


# ─── Offline proxies (verbatim from the W11 course package) ──────────────────
_STOP = {
    "the", "a", "an", "and", "or", "but", "if", "of", "to", "in", "on", "for",
    "with", "is", "are", "was", "were", "be", "been", "as", "at", "by", "it",
    "this", "that", "these", "those", "from", "your", "you", "may", "must",
    "can", "do", "does", "how", "what", "who", "i", "my", "me", "we", "our",
    "per", "up", "any", "all", "via", "not", "no", "they", "their",
}


def _tokens(text: str) -> set[str]:
    if not text:
        return set()
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 2 and t not in _STOP}


def _overlap_fraction(a: set[str], b: set[str]) -> float:
    """Fraction of `a`'s tokens that appear in `b`. Empty `a` -> 0.0."""
    return len(a & b) / len(a) if a else 0.0


def _faithfulness_proxy(r: dict) -> float:
    return _overlap_fraction(_tokens(r.get("answer", "")), _tokens(" ".join(r.get("contexts", []))))


def _answer_relevance_proxy(r: dict) -> float:
    q, ans = _tokens(r.get("question", "")), _tokens(r.get("answer", ""))
    if not q:
        return 0.0
    return round(0.5 * _overlap_fraction(q, ans) + 0.5 * (1.0 if q & ans else 0.0), 4)


def _context_precision_proxy(r: dict) -> float:
    gt, contexts = _tokens(r.get("ground_truth", "")), r.get("contexts", []) or []
    return sum(1 for c in contexts if _tokens(c) & gt) / len(contexts) if contexts else 0.0


def _context_recall_proxy(r: dict) -> float:
    return _overlap_fraction(_tokens(r.get("ground_truth", "")), _tokens(" ".join(r.get("contexts", []))))


_PROXIES = {"faithfulness": _faithfulness_proxy, "answer_relevance": _answer_relevance_proxy,
            "context_precision": _context_precision_proxy, "context_recall": _context_recall_proxy}


def score_offline(rows: list[dict], names=METRIC_NAMES) -> dict[str, MetricResult]:
    out = {}
    for name in names:
        per_row = {r["id"]: round(_PROXIES[name](r), 4) for r in rows}
        out[name] = MetricResult(name, "offline-proxy", _aggregate(per_row), per_row)
    return out


# ─── Live RAGAS (eval venv only) ─────────────────────────────────────────────
def score_live(rows: list[dict], judge_model: str = LIVE_JUDGE_MODEL,
               embed_model: str = LIVE_EMBED_MODEL,
               metrics: tuple[str, ...] = METRIC_NAMES) -> tuple[dict[str, MetricResult], dict]:
    """The RAGAS metrics (all four by default) in one evaluate() call. Returns (results, run_info).

    run_info: ragas version, judge + embedding model, estimated judge cost (USD), seconds, job timeout.
    """
    unknown = set(metrics) - set(METRIC_NAMES)
    if unknown:
        raise ValueError(f"unknown metric(s): {sorted(unknown)}")
    import time
    import warnings

    import ragas
    from langchain_openai import ChatOpenAI, OpenAIEmbeddings
    from ragas import EvaluationDataset, RunConfig, evaluate
    from ragas.cost import get_token_usage_for_openai
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from ragas.llms import LangchainLLMWrapper
    with warnings.catch_warnings():                       # 0.4.x warns these are moving to .collections
        warnings.simplefilter("ignore", DeprecationWarning)
        from ragas.metrics import answer_relevancy, context_precision, context_recall, faithfulness

    # answer_relevancy asks the judge for 3 generated questions in one call (n=3); through the LangChain
    # wrapper only 1 comes back ("LLM returned 1 generations instead of requested 3"). Make it explicit:
    # strictness 1 = one generated question per answer (noisier; the W11 baseline measures that noise).
    from copy import copy
    answer_relevancy = copy(answer_relevancy)
    answer_relevancy.strictness = 1
    ds = EvaluationDataset.from_list([{
        "user_input": r["question"], "response": r["answer"],
        "retrieved_contexts": list(r.get("contexts") or [""]), "reference": r.get("ground_truth", ""),
    } for r in rows])
    llm = LangchainLLMWrapper(ChatOpenAI(model=judge_model, temperature=0, timeout=JUDGE_CALL_TIMEOUT_S))
    emb = LangchainEmbeddingsWrapper(OpenAIEmbeddings(model=embed_model))
    ragas_metric = {"faithfulness": faithfulness, "answer_relevance": answer_relevancy,
                    "context_precision": context_precision, "context_recall": context_recall}
    columns = {"faithfulness": "faithfulness", "answer_relevance": "answer_relevancy",
               "context_precision": "context_precision", "context_recall": "context_recall"}
    names = [m for m in METRIC_NAMES if m in metrics]
    t0 = time.perf_counter()
    result = evaluate(ds, metrics=[ragas_metric[m] for m in names],
                      llm=llm, embeddings=emb, token_usage_parser=get_token_usage_for_openai,
                      run_config=RunConfig(timeout=RAGAS_JOB_TIMEOUT_S),
                      show_progress=False, raise_exceptions=False)
    seconds = round(time.perf_counter() - t0, 1)
    df = result.to_pandas()
    out = {}
    for name in names:
        col = columns[name]
        per_row = {}
        for i, r in enumerate(rows):
            v = df[col].iloc[i]
            per_row[r["id"]] = None if v is None or (isinstance(v, float) and math.isnan(v)) else round(float(v), 4)
        out[name] = MetricResult(name, "live", _aggregate(per_row), per_row)
    rin, rout = _JUDGE_RATES.get(judge_model, (0.0, 0.0))
    try:
        cost = round(float(result.total_cost(cost_per_input_token=rin, cost_per_output_token=rout)), 4)
    except Exception:                                     # token usage not reported: say so, don't guess
        cost = None
    info = {"ragas_version": ragas.__version__, "judge_model": judge_model, "embed_model": embed_model,
            "answer_relevancy_strictness": 1,
            "judge_cost_usd": cost, "seconds": seconds, "job_timeout_s": RAGAS_JOB_TIMEOUT_S}
    return out, info


def score_all(rows: list[dict]) -> dict[str, MetricResult]:
    """Offline proxies, or live RAGAS when available (the course's entry point)."""
    if offline_mode():
        return score_offline(rows)
    return score_live(rows)[0]
