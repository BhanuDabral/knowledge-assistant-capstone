"""tests/test_multiagent_compare.py — W19: the call-count model behind docs/wk19-comparison.md. Offline, synthetic rows
(the real rows in data/eval_rows/ are git-ignored)."""
import json

import pytest

from scripts import multiagent_compare as mc
from src.agents.tools import TOOL_CLASSES

NOTEBOOK_TASKS = [["research", "draft"], ["research", "compute", "write"], ["research"],
                  ["research", "compute", "summarise"], ["research"]]


def test_reproduces_the_notebook_15_vs_36():
    """W19 Notebook 1 section 5: 15 single-agent calls vs 36 for a supervisor + 2 workers (2.4x)."""
    assert sum(mc.notebook_single(t) for t in NOTEBOOK_TASKS) == 15
    assert sum(mc.notebook_supervisor_worker(t, 2) for t in NOTEBOOK_TASKS) == 36
    assert sum(mc.notebook_supervisor_worker(t, 3) for t in NOTEBOOK_TASKS) == 40      # exercise 2: more = more


def test_every_built_tool_has_a_worker_in_both_designs():
    names = {cls.name for cls in TOOL_CLASSES}
    assert names == set(mc.WORKERS_3) == set(mc.WORKERS_2)
    assert len(set(mc.WORKERS_3.values())) == 3 and len(set(mc.WORKERS_2.values())) == 2


def test_single_agent_calls_are_tool_calls_plus_answer_plus_plan():
    assert mc.single_calls([]) == 1
    assert mc.single_calls(["search_documents"]) == 2
    assert mc.single_calls(["query_sql", "calculate"], planned=True) == 4


@pytest.mark.parametrize("tools, full, lean, handoffs", [
    (["search_documents"], 5, 4, 3),                       # one worker: decompose + (plan, call, return) + synth
    (["query_sql", "calculate"], 6, 5, 3),                 # same worker (data) twice
    (["search_documents", "query_sql"], 8, 6, 5),          # two workers: each pays plan + return
    ([], 2, 2, 0),                                         # no tool: decompose + answer
])
def test_multi_agent_calls_by_owning_worker(tools, full, lean, handoffs):
    assert mc.multi_calls(tools, mc.WORKERS_3) == full
    assert mc.multi_calls(tools, mc.WORKERS_3, lean=True) == lean
    assert mc.hand_offs(tools, mc.WORKERS_3) == handoffs


def test_multi_agent_never_cheaper_than_the_single_agent():
    """Notebook 1, exercise 4, on the capstone's model: overhead is a fixed tax, no break-even."""
    tools = list(mc.WORKERS_3)
    for n in range(0, 7):
        seq = [tools[i % len(tools)] for i in range(n)]
        for planned in (False, True):
            assert mc.multi_calls(seq, mc.WORKERS_3, lean=True) >= mc.single_calls(seq, planned)


def test_parallel_workers_still_put_supervisor_calls_on_the_critical_path():
    tools = ["search_documents", "query_sql"]
    assert mc.critical_path_calls(tools, mc.WORKERS_3, lean=True) == 4 > mc.single_calls(tools)


def _rows(tmp_path):
    kpi5 = [{"id": "doc_1", "trace": [{"tool": "search_documents"}], "cost_usd": 0.0004, "latency_s": 2.0},
            {"id": "sql_1", "trace": [{"tool": "query_sql"}], "cost_usd": 0.0004, "latency_s": 2.0}]
    plan = {"off": [{"id": "ms_1", "tools": ["search_documents", "query_sql"], "planned": False,
                     "cost_usd": 0.0006, "latency_s": 6.0}],
            "always": [{"id": "ms_1", "tools": ["search_documents", "query_sql"], "planned": True,
                        "cost_usd": 0.0008, "latency_s": 8.0}]}
    (tmp_path / "m3-graph-kpi5.agent.json").write_text(json.dumps(kpi5))
    (tmp_path / "w17-plan.plan.json").write_text(json.dumps(plan))
    return mc.load_rows(tmp_path)


def test_summary_uses_measured_cost_per_call_and_does_not_pool_plan_always(tmp_path):
    qs = _rows(tmp_path)
    assert len(qs) == 4 and len(mc.headline(qs)) == 3        # ms_1 once in the headline
    r = mc.summarise(mc.headline(qs), mc.WORKERS_3)
    assert r["single"] == 2 + 2 + 3 and r["lean"] == 4 + 4 + 6
    assert r["usd_per_call"] == pytest.approx(0.0014 / 7)
    assert r["usd_lean"] == pytest.approx(14 * 0.0014 / 7 / 3)
    text = mc.report(qs)
    assert "Supervisor + 3 workers" in text and "plan always" in text and "ms_1" in text
