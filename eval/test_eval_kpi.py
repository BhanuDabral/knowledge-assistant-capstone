"""The 8-KPI dashboard: 6 numbers + 2 honest N/A, one kb_version per run, the task-success rule."""
import pytest

from src.eval.kpi import (ESCALATION_NA, TOOL_SUCCESS_NA, compute_kpis, judge_task_success,
                          offline_task_success, reportable_count)


@pytest.fixture(scope="module")
def dashboard(rows, metrics):
    return compute_kpis(rows, metrics, offline_task_success(rows, metrics))


def test_six_numeric_and_two_na(dashboard):
    k = dashboard["kpis"]
    assert reportable_count(k) == (6, 2)
    assert k["5_tool_success_rate"] == TOOL_SUCCESS_NA and k["8_escalation_rate"] == ESCALATION_NA


def test_hallucination_is_one_minus_faithfulness(dashboard):
    k = dashboard["kpis"]
    assert k["3_hallucination_rate"] == pytest.approx(1 - k["2_grounded_response_rate"], abs=1e-4)


def test_seeded_failures_fail_task_success(rows, metrics):
    success = offline_task_success(rows, metrics)
    assert not any(success[i] for i in ("g019", "g005", "g015"))


def test_task_success_rule_format_never_rescues():
    assert judge_task_success(3, 3) and judge_task_success(4, 4)
    assert not judge_task_success(2, 4) and not judge_task_success(4, 2)


def test_a_run_mixing_kb_versions_is_refused(rows, metrics):
    mixed = [dict(r) for r in rows]
    mixed[0]["kb_version"] = "capstone_chunks_v3@2027-Q1"
    with pytest.raises(ValueError, match="kb_versions"):
        compute_kpis(mixed, metrics, offline_task_success(mixed, metrics))


def test_cache_split_and_answerable_view(dashboard):
    x, a = dashboard["extras"], dashboard["answerable"]
    assert x["kb_version"] == "offline-synthetic" and x["eval_mode"] == "offline-proxy"
    assert x["n_cache_hits"] == 13 and x["cache_hit_accuracy"] is not None
    assert a["n"] == 18
