"""tests/test_ragas_rescore.py — W20: the RAGAS job timeout and `score --missing`.

Context precision makes one judge call per passage; a 13-passage agent row (g004, both better-tools runs) ran
past RAGAS's 180 s per-job default and came back NaN. score_live now passes RunConfig(timeout=600), and
`score --missing` re-scores only the empty (row, metric) pairs. ragas is not installed in the app venv, so
score_live runs here against stub modules that record what evaluate() was given. No network, no cost.
"""
from __future__ import annotations

import json
import sys
import types

import pytest

from src.eval import ragas_metrics


# ─── stub ragas + langchain_openai ──────────────────────────────────────────
class _Col:
    def __init__(self, values):
        self.iloc = values


class _Result:
    def __init__(self, cols):
        self._cols = cols

    def to_pandas(self):
        return self._cols                                   # score_live reads df[col].iloc[i]

    def total_cost(self, cost_per_input_token, cost_per_output_token):
        return 0.0123


@pytest.fixture
def stub_ragas(monkeypatch):
    seen = {}

    class RunConfig:
        def __init__(self, timeout=180, max_workers=16):
            self.timeout, self.max_workers = timeout, max_workers

    class EvaluationDataset:
        @staticmethod
        def from_list(items):
            seen["n_rows"] = len(items)
            return items

    def evaluate(ds, metrics, **kw):
        seen["metrics"] = [m.name for m in metrics]
        seen.update(kw)
        cols = {"faithfulness": [0.5] * len(ds), "answer_relevancy": [0.6] * len(ds),
                "context_precision": [0.7, float("nan")][: len(ds)], "context_recall": [0.8] * len(ds)}
        return _Result({k: _Col(v) for k, v in cols.items()})

    def metric(name):
        return types.SimpleNamespace(name=name, strictness=3)

    mods = {
        "ragas": types.SimpleNamespace(__version__="0.4.4", EvaluationDataset=EvaluationDataset,
                                       RunConfig=RunConfig, evaluate=evaluate),
        "ragas.cost": types.SimpleNamespace(get_token_usage_for_openai=lambda *a: None),
        "ragas.embeddings": types.SimpleNamespace(LangchainEmbeddingsWrapper=lambda e: e),
        "ragas.llms": types.SimpleNamespace(LangchainLLMWrapper=lambda llm: llm),
        "ragas.metrics": types.SimpleNamespace(faithfulness=metric("faithfulness"),
                                               answer_relevancy=metric("answer_relevancy"),
                                               context_precision=metric("context_precision"),
                                               context_recall=metric("context_recall")),
        "langchain_openai": types.SimpleNamespace(ChatOpenAI=lambda **kw: seen.setdefault("chat", kw),
                                                  OpenAIEmbeddings=lambda **kw: kw),
    }
    for name, mod in mods.items():
        monkeypatch.setitem(sys.modules, name, mod)
    return seen


ROWS = [{"id": "g001", "question": "q1", "answer": "a1", "contexts": ["c"], "ground_truth": "t"},
        {"id": "g004", "question": "q4", "answer": "a4", "contexts": ["c"] * 13, "ground_truth": "t"}]


def test_score_live_passes_the_job_timeout(stub_ragas):
    results, info = ragas_metrics.score_live(ROWS)
    assert stub_ragas["run_config"].timeout == ragas_metrics.RAGAS_JOB_TIMEOUT_S == 600
    assert stub_ragas["chat"]["timeout"] == ragas_metrics.JUDGE_CALL_TIMEOUT_S == 120
    assert info["job_timeout_s"] == 600 and info["judge_cost_usd"] == 0.0123
    assert set(results) == set(ragas_metrics.METRIC_NAMES)
    assert results["context_precision"].per_row == {"g001": 0.7, "g004": None}     # NaN -> None, not 0
    assert results["context_precision"].n_failed == 1


def test_score_live_scores_only_the_metrics_asked_for(stub_ragas):
    results, _ = ragas_metrics.score_live(ROWS[1:], metrics=("context_precision",))
    assert stub_ragas["metrics"] == ["context_precision"] and stub_ragas["n_rows"] == 1
    assert list(results) == ["context_precision"]


def test_score_live_rejects_an_unknown_metric():
    with pytest.raises(ValueError, match="unknown metric"):
        ragas_metrics.score_live(ROWS, metrics=("precision_at_k",))


# ─── score --missing ─────────────────────────────────────────────────────────
def _run():
    full = {"faithfulness": 0.5, "answer_relevance": 0.6, "context_precision": 0.7, "context_recall": 0.8}
    return {"label": "t-run", "mode": "live", "score_info": {"judge_cost_usd": 0.7},
            "rows": [{"id": "g001", "scores": dict(full)},
                     {"id": "g004", "scores": {**full, "context_precision": None}},
                     {"id": "g009"}]}                                        # never scored: not "missing"


def test_missing_by_metric():
    from scripts.run_ragas_eval import missing_by_metric
    assert missing_by_metric(_run()["rows"]) == {"context_precision": ["g004"]}


def test_score_missing_fills_only_the_gap(monkeypatch, tmp_path):
    import scripts.run_ragas_eval as rre
    monkeypatch.setattr(rre, "ROWS_DIR", tmp_path)
    (tmp_path / "t-run.json").write_text(json.dumps(_run()))
    calls = []

    def fake_score_live(rows, metrics):
        calls.append(([r["id"] for r in rows], metrics))
        per_row = {r["id"]: 0.25 for r in rows}
        return ({metrics[0]: ragas_metrics.MetricResult(metrics[0], "live", 0.25, per_row)},
                {"judge_cost_usd": 0.03, "seconds": 40.0, "job_timeout_s": 600})

    monkeypatch.setattr(ragas_metrics, "score_live", fake_score_live)
    assert rre.main(["score", "--label", "t-run", "--missing"]) == 0
    assert calls == [(["g004"], ("context_precision",))]
    run = json.loads((tmp_path / "t-run.json").read_text())
    assert run["rows"][1]["scores"]["context_precision"] == 0.25
    assert run["rows"][0]["scores"]["context_precision"] == 0.7                 # untouched
    assert run["score_info"]["judge_cost_usd"] == 0.7                           # the original run's cost stays
    rs = run["score_info"]["rescored"][0]
    assert rs["ids"] == ["g004"] and rs["filled"] == ["g004"] and rs["judge_cost_usd"] == 0.03
    assert rre.main(["score", "--label", "t-run", "--missing"]) == 0            # second time: nothing to do
    assert len(calls) == 1


def test_score_missing_refuses_offline_runs(monkeypatch, tmp_path):
    import scripts.run_ragas_eval as rre
    monkeypatch.setattr(rre, "ROWS_DIR", tmp_path)
    (tmp_path / "t-run.json").write_text(json.dumps({**_run(), "mode": "offline-proxy"}))
    with pytest.raises(SystemExit, match="live RAGAS runs only"):
        rre.main(["score", "--label", "t-run", "--missing"])
