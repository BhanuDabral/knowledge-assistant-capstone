"""The four metrics, offline: deterministic, labelled as proxies, and they catch the seeded failures."""
import math

from src.eval.ragas_metrics import LAYER, METRIC_NAMES, MetricResult, _aggregate, offline_mode, score_offline


def test_offline_results_are_labelled_proxies(metrics):
    assert offline_mode()
    assert set(metrics) == set(METRIC_NAMES)
    assert all(m.mode == "offline-proxy" and len(m.per_row) == 20 for m in metrics.values())


def test_proxies_are_deterministic(rows, metrics):
    again = score_offline(rows)
    assert {n: m.per_row for n, m in again.items()} == {n: m.per_row for n, m in metrics.items()}


def test_seeded_failures_are_the_lowest_faithfulness_rows(metrics):
    lowest = sorted(metrics["faithfulness"].per_row.items(), key=lambda kv: kv[1])[:3]
    assert {rid for rid, _ in lowest} == {"g019", "g005", "g015"}


def test_retrieval_misses_show_on_context_recall_not_faithfulness_alone(metrics):
    recall = metrics["context_recall"].per_row
    assert recall["g005"] < 0.5 and recall["g015"] < 0.5          # retrieval layer
    assert recall["g019"] == 1.0                                   # g019's fault is generation


def test_layers_two_answer_two_retrieval():
    assert sorted(LAYER.values()) == ["generation", "generation", "retrieval", "retrieval"]


def test_failed_judge_rows_are_counted_not_scored():
    m = MetricResult("faithfulness", "live", _aggregate({"a": 1.0, "b": None}), {"a": 1.0, "b": None})
    assert m.aggregate == 1.0 and m.n_failed == 1
    assert math.isnan(_aggregate({"a": None}))                    # never a fake 0.0
