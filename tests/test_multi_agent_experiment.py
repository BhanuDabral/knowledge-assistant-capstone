"""tests/test_multi_agent_experiment.py — M4: the supervisor + 2 workers graph, offline (scripted routers, no key)."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest
from pydantic import BaseModel

from src.agents.injection import InjectionDefense
from src.agents.router import Decision, ScriptedRouter
from src.agents.toolkit.base import Tool
from src.agents.toolkit.calculate import CalculateTool
from src.agents.toolkit.send_answer_email import SendAnswerEmailTool

ROOT = Path(__file__).resolve().parent.parent


def load(name):
    spec = importlib.util.spec_from_file_location(f"m4_{name}", ROOT / "experiments" / "multi-agent" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod                      # LangGraph resolves the state's type hints through sys.modules
    spec.loader.exec_module(mod)
    return mod


sup = load("supervisor")
call, answer = Decision.call, Decision.answer
CID = "feat-principles-final:p5:c15"


class FakeSearch(Tool):
    name, untrusted_output = "search_documents", True

    class Args(BaseModel):
        query: str
        k: int = 3

    def run(self, query, k=3):
        return f"search_documents: 1 passages for {query!r}\n[{CID}] FEAT.pdf p.5: Fairness, Ethics, Accountability, Transparency"


def team(supervisor, retrieval=(), tools=(), extra=(), **kw):
    scripts = {"supervisor": ScriptedRouter(list(supervisor)), "retrieval_worker": ScriptedRouter(list(retrieval)),
               "tool_worker": ScriptedRouter(list(tools))}
    t = sup.SupervisorTeam([FakeSearch(), CalculateTool(), *extra], lambda role, _p: scripts[role], pii_mode="regex", **kw)
    t.scripts = scripts
    return t


def test_a_document_question_goes_to_the_retrieval_worker_and_back():
    t = team([call("ask_retrieval_worker", task="list the FEAT principles"), answer(f"Fairness and three more [{CID}]")],
             retrieval=[call("search_documents", query="FEAT"), answer(f"The four principles [{CID}]")])
    r = t.run("What are the FEAT principles?")
    assert r["answer"] == f"Fairness and three more [{CID}]" and r["stop_reason"] == "final"
    assert [(s["agent"], s["tool"], s["status"]) for s in r["steps"]] == [("retrieval_worker", "search_documents", "ok")]
    assert r["llm_calls"] == 4                       # supervisor · worker · worker · supervisor (the single agent needs 2)
    assert r["handoffs"][0]["task"] == "list the FEAT principles"


def test_two_workers_can_serve_one_question():
    t = team([call("ask_retrieval_worker", task="a"), call("ask_tool_worker", task="b"), answer("done")],
             retrieval=[call("search_documents", query="x"), answer("found")],
             tools=[call("calculate", expression="9 / 15 * 100"), answer("60")])
    r = t.run("q")
    assert [h["worker"] for h in r["handoffs"]] == ["retrieval_worker", "tool_worker"]
    assert [s["agent"] for s in r["steps"]] == ["retrieval_worker", "tool_worker"] and r["llm_calls"] == 7


def test_the_supervisor_sees_reports_not_passages():
    seen = []
    t = team([], retrieval=[call("search_documents", query="x"), answer("SHORT REPORT")])

    def fn(_q, _tools, history):
        seen.append(json.dumps(history))
        return answer("ok") if history else call("ask_retrieval_worker", task="t")
    t.scripts["supervisor"].fn = fn
    t.run("q")
    assert "SHORT REPORT" in seen[-1] and "Fairness, Ethics" not in seen[-1]


def test_each_worker_has_only_its_own_tools():
    t = team([answer("x")])
    assert set(t.workers["retrieval_worker"].by_name) == {"search_documents"}
    assert "search_documents" not in t.workers["tool_worker"].by_name
    assert {n for names in sup.WORKERS.values() for n in names} == {
        "search_documents", "query_sql", "calculate", "search_web", "send_answer_email"}      # the single agent's five


@pytest.mark.parametrize("max_tool_calls,tool_calls,handoffs", [(4, 3, 3), (2, 2, 2)])
def test_handoffs_and_tool_calls_are_bounded(max_tool_calls, tool_calls, handoffs):
    t = team([], max_tool_calls=max_tool_calls)
    t.scripts["supervisor"].fn = lambda *_: call("ask_tool_worker", task="again")
    n = iter(range(100))
    t.scripts["tool_worker"].fn = lambda _q, _t, h: answer("report") if h else call("calculate", expression=f"1 + {next(n)}")
    r = t.run("q")
    assert r["stop_reason"] == "max_steps" and len(r["steps"]) == tool_calls and len(r["handoffs"]) == handoffs
    assert "report" in r["answer"]                    # never an empty-handed stop


def test_a_cost_cap_stops_further_handoffs():
    pricey = call("ask_tool_worker", task="t")
    pricey.cost_usd = sup.COST_CAP_USD
    r = team([pricey]).run("q")
    assert r["stop_reason"] == "cost_limit" and r["steps"] == []


def test_an_invented_citation_is_removed():
    r = team([call("ask_retrieval_worker", task="t"), answer("As stated [made-up-doc:p1:c1].")],
             retrieval=[call("search_documents", query="x"), answer("r")]).run("q")
    assert r["dropped_citations"] == ["made-up-doc:p1:c1"]


def test_personal_data_never_reaches_a_router():
    seen = []
    t = team([])
    t.scripts["supervisor"].fn = lambda q, *_: (seen.append(q), answer("ok"))[1]
    r = t.run("Email jane.tan@example.com the FEAT principles")
    assert "jane.tan@example.com" not in seen[0] and r["pii_redacted"]


def test_an_email_is_blocked_without_approval(tmp_path):
    t = team([call("ask_tool_worker", task="send it"), answer("not sent")],
             tools=[call("send_answer_email", to="risk-team", subject="s", body="b"), answer("blocked")],
             extra=[SendAnswerEmailTool(tmp_path / "outbox.db")])
    assert t.run("q")["steps"][0]["status"] == "blocked"


def test_the_app_does_not_use_the_experiment():
    files = [*(ROOT / "src").rglob("*.py"), *(ROOT / "api").rglob("*.py"), *(ROOT / "ui").rglob("*.py")]
    assert files and not [p for p in files if "SupervisorTeam" in p.read_text(encoding="utf-8")]


def test_the_injection_layers_are_on_by_default():
    assert isinstance(team([answer("x")]).workers["retrieval_worker"].injection, InjectionDefense)


# ─── the runner ───────────────────────────────────────────────────────────────
def test_page_hits_are_counted_over_every_passage_read():
    run = load("run_experiment")
    steps = [{"tool": "search_documents", "status": "ok", "observation": f"x\n[{CID}] FEAT.pdf p.5: a\n[b:p7:c1] B v1.1.pdf p.7–9: b"},
             {"tool": "search_documents", "status": "degraded", "observation": "[c:p1:c1] C.pdf p.1: c"}]
    assert run.passages_read(steps) == [{"source": "FEAT.pdf", "page_start": 5, "page_end": 5},
                                        {"source": "B v1.1.pdf", "page_start": 7, "page_end": 9}]


def test_model_calls_are_counted_the_same_way_in_both_arms():
    run = load("run_experiment")
    one = {"steps": [1, 2], "stop_reason": "final", "planned": True}
    assert run.llm_calls(one) == 4 and run.llm_calls({"steps": [1], "stop_reason": "max_steps"}) == 1
    assert run.llm_calls({"llm_calls": 7, "steps": []}) == 7


def test_the_rules_need_quality_and_affordability():
    run = load("run_experiment")
    base = {"success": 7, "accuracy": 2.0, "faithfulness": .6, "hits": 15, "selection": 20, "cost": 1.0, "p95": 5.0}
    better = {**base, "success": 9.5, "cost": 1.4}
    assert run.decide(base, better, 0)["adopt"]
    assert not run.decide(base, {**better, "cost": 2.0}, 0)["adopt"]       # better, but not affordable
    assert not run.decide(base, base, 0)["adopt"]                          # a tie keeps the simpler system
    assert not run.decide(base, better, 2)["adopt"]                        # it broke two questions


def test_an_unjudged_run_is_shown_as_unjudged_never_as_a_score():
    run = load("run_experiment")
    row = {"id": "g1", "bucket": "happy", "scores": {"faithfulness": .5}, "latency_ms": 1000, "tool_steps": [], "cost_usd": .001,
           "llm_calls": 2, "stop_reason": "final", "page_hit": True}
    tool = {"id": "t1", "ok": True, "steps": 1, "steps_ok": 1, "latency_s": 1.0, "cost_usd": .001, "llm_calls": 2, "stop_reason": "final"}
    step = {"facts": True, "cost_usd": .001, "llm_calls": 2, "latency_s": 1.0, "stop_reason": "final"}
    pending = run.stats({"rows": [row], "tool_rows": [tool], "multistep": [step]})
    assert pending["success"] is None and pending["accuracy"] is None and pending["faithfulness"] == .5
    assert run.mean_of([None, 6]) == 6


def test_a_refusal_of_an_answerable_question_is_counted_apart_from_the_judge():
    run = load("run_experiment")
    base = {"scores": {}, "latency_ms": 1000, "tool_steps": [], "cost_usd": 0, "llm_calls": 1, "stop_reason": "final", "page_hit": None,
            "task_success": True, "accuracy": 4, "groundedness": 4, "declined": True}
    tool = {"id": "t1", "ok": True, "steps": 1, "steps_ok": 1, "latency_s": 1.0, "cost_usd": 0, "llm_calls": 1, "stop_reason": "final"}
    step = {"facts": None, "cost_usd": 0, "llm_calls": 1, "latency_s": 1.0, "stop_reason": "final"}
    s = run.stats({"rows": [{**base, "id": "g1", "bucket": "happy"}, {**base, "id": "g2", "bucket": "edge"}], "tool_rows": [tool], "multistep": [step]})
    assert s["success"] == 2 and s["answered"] == 1            # refusing the unanswerable one is right
