"""Thresholds: set from live baselines (never proxies), not on the floor, and enforced.

The regression gate: after a new live run (scripts/run_ragas_eval.py rows/score/report --label L),
    EVAL_RUN=L python -m pytest eval -q
fails if that run falls below any bar in eval/thresholds.json. Without EVAL_RUN the gate test is
skipped and the rest of the file checks the thresholds themselves against the stored baselines.
No API calls: everything is read from eval/thresholds.json and data/answers.db.
"""
import json
import os

import pytest

from src.eval.golden import bucket_of
from src.eval.results_store import run_aggregates

from .conftest import ROOT

THRESHOLDS = json.loads((ROOT / "eval" / "thresholds.json").read_text())
BARS = THRESHOLDS["thresholds"]
MAX_GAP = 0.15                     # a bar more than this below its baseline would test (almost) nothing


@pytest.fixture(scope="module")
def excluded(golden):
    """The population the bars were set on: the 18 answerable entries, or all 20."""
    if THRESHOLDS["_population"].startswith("18"):
        return frozenset(e.id for e in golden if bucket_of(e.notes) == "edge")
    return frozenset()


def test_thresholds_record_their_rule_and_live_baselines():
    assert "lowest baseline run" in THRESHOLDS["_rule"]
    assert len(THRESHOLDS["_baseline_runs"]) >= 2
    assert all(label.startswith("wk11-live") for label in THRESHOLDS["_baseline_runs"])
    assert set(BARS) == {"faithfulness", "answer_relevance", "context_precision", "context_recall",
                         "task_success_rate"}


@pytest.mark.parametrize("metric", sorted(BARS))
def test_no_threshold_theatre(metric):
    bar = BARS[metric]
    assert 0 < bar["bar"] < bar["baseline_min"]                       # below the baseline, above zero
    assert bar["baseline_min"] - bar["bar"] <= MAX_GAP, f"{metric}: bar too far below its baseline"
    assert bar["bar"] != 0.30                                         # the tutorial default


@pytest.mark.parametrize("label", THRESHOLDS["_baseline_runs"])
def test_baseline_runs_clear_every_bar_and_use_one_kb(label, excluded):
    agg = run_aggregates(label, excluded, ROOT / "data" / "answers.db")
    assert agg["n"] > 0, f"{label} not found in data/answers.db"
    assert agg["kb_versions"] == [THRESHOLDS["_kb_version"]]
    for metric, bar in BARS.items():
        assert agg[metric] >= bar["bar"], f"{label}: {metric} {agg[metric]:.3f} < bar {bar['bar']}"


@pytest.mark.skipif(not os.getenv("EVAL_RUN"), reason="set EVAL_RUN=<label> to gate a new live run")
def test_regression_gate_new_run_clears_every_bar(excluded):
    label = os.environ["EVAL_RUN"]
    agg = run_aggregates(label, excluded, ROOT / "data" / "answers.db")
    assert agg["n"] > 0, f"run {label!r} not in data/answers.db: run scripts/run_ragas_eval.py report first"
    if agg["kb_versions"] != [THRESHOLDS["_kb_version"]]:
        pytest.fail(f"{label} ran on {agg['kb_versions']}, thresholds were set on {THRESHOLDS['_kb_version']}: "
                    "re-baseline before comparing (different KB)")
    failures = gate_failures(agg)
    assert not failures, f"{label} regressed below the bars: {failures}"


def gate_failures(agg: dict) -> dict:
    """Metrics of a run that fall below their bar (a missing score counts as a failure)."""
    return {m: agg[m] if agg[m] is None else round(agg[m], 3)
            for m, b in BARS.items() if agg[m] is None or agg[m] < b["bar"]}


def test_the_gate_can_fail():
    """A gate that can't fail tests nothing: a run 0.05 below every baseline, or with a missing score, trips it."""
    regressed = {m: b["baseline_min"] - 0.05 - max(b["spread"], 0.03) for m, b in BARS.items()}
    assert set(gate_failures(regressed)) == set(BARS)
    at_baseline = {m: b["baseline_min"] for m, b in BARS.items()}
    assert gate_failures(at_baseline) == {}
    assert "faithfulness" in gate_failures({**at_baseline, "faithfulness": None})
    assert "judge" in THRESHOLDS["_judge"]["task_success_judge"] and THRESHOLDS["_judge"]["ragas_version"]
