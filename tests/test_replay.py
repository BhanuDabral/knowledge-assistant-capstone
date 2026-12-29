"""W22 — record/replay for the agent (src/debug/replay.py). Offline: scripted model, stub search, temp databases."""
from __future__ import annotations

import json

import numpy as np
import pytest
from pydantic import BaseModel

from src.agents.agent import Agent
from src.agents.approvals import ApprovalLog
from src.agents.graph import GraphAgent
from src.agents.router import Decision, ScriptedRouter
from src.agents.toolkit import CalculateTool
from src.agents.toolkit.base import Tool
from src.debug import replay as rp
from src.pipeline.settings import Settings
from src.rag.naive_rag import RagIndex


class _Args(BaseModel):
    query: str


class Search(Tool):
    """Two passages for anything, one more for 'more', nothing for 'zzz'."""
    name, description, Args, untrusted_output = "search_documents", "Search.", _Args, True
    runs = 0

    def run(self, query: str) -> str:
        Search.runs += 1
        if query == "zzz":
            return "search_documents: no passages matched"
        extra = "\n[guide:p3:c9] Guide.pdf p.3: SECRET CORPUS TEXT nine" if query == "more" else ""
        return ("search_documents: passages\n[guide:p1:c1] Guide.pdf p.1: SECRET CORPUS TEXT one\n"
                "[guide:p2:c5] Guide.pdf p.2: SECRET CORPUS TEXT five" + extra)


def call(name, cost=0.0, **args):
    return Decision(tool_call=(name, args), cost_usd=cost)


def graph(script, tmp_path, plan=None, **kw):
    return GraphAgent([Search(), CalculateTool()], ScriptedRouter(script, plan=plan), pii_mode="regex",
                      approvals=ApprovalLog(tmp_path / "a.db"), **kw)


SCRIPT = [call("search_documents", 0.0002, query="feat"), call("calculate", 0.0003, expression="2 + 2"),
          Decision(final="Four [guide:p1:c1].", cost_usd=0.0001)]


@pytest.fixture
def recorded(tmp_path):
    agent = graph(list(SCRIPT), tmp_path)
    r, rec = rp.record(agent, "How many principles?")
    return agent, r, rec


# ─── record → replay ────────────────────────────────────────────────────────
def test_replay_gives_the_same_run_without_the_model(recorded):
    agent, r, rec = recorded
    model, before = agent.router, agent.router.calls
    ran = Search.runs
    for _ in range(3):
        again = rp.replay(agent, rec)
        assert again["answer"] == r["answer"] and again["replay"] == {"same_signature": True, "exhausted": False, "unused": 0}
    assert model.calls == before                      # no model call
    assert Search.runs == ran + 3                     # the tools ran for real


def test_the_agents_own_router_is_put_back(recorded, tmp_path):
    agent, _, rec = recorded
    router = agent.router
    rp.replay(agent, rec)
    assert agent.router is router and agent._loop.router is router

    def boom(*a):
        raise RuntimeError("model down")
    broken = graph([], tmp_path)
    broken.router.fn = boom
    own = broken.router
    with pytest.raises(RuntimeError):
        rp.record(broken, "q")
    assert broken.router is own


def test_the_planner_is_recorded_too(tmp_path):
    plan = json.dumps({"steps": [{"tool": "search_documents", "purpose": "find"}, {"tool": "calculate", "purpose": "add"}]})
    agent = graph(list(SCRIPT), tmp_path, plan=plan, planner="always")
    r, rec = rp.record(agent, "q")
    assert rec.decisions[0]["kind"] == "plan" and r["planned"]
    again = rp.replay(agent, rec)
    assert again["plan"] == r["plan"] and agent.router.plan_calls == 1


def test_works_on_the_loop_runtime(tmp_path):
    agent = Agent([Search(), CalculateTool()], ScriptedRouter(list(SCRIPT)))
    r, rec = rp.record(agent, "q")
    assert rec.runtime == "loop" and rp.replay(agent, rec)["answer"] == r["answer"]


def test_recorded_cost_keeps_the_cost_cap_behaviour(tmp_path):
    agent = graph([call("search_documents", 0.0015, query="a"), call("search_documents", 0.0015, query="b"),
                   Decision.answer("never reached")], tmp_path)
    r, rec = rp.record(agent, "q")
    assert r["stop_reason"] == "cost_limit" == rp.replay(agent, rec)["stop_reason"]


def test_a_recording_survives_the_disk(recorded, tmp_path):
    _, _, rec = recorded
    assert rp.Recording.load(rec.save(tmp_path / "x" / "r.json")) == rec


# ─── inject a bug ───────────────────────────────────────────────────────────
def test_an_injected_bug_is_repeatable_and_localised(recorded):
    agent, _, rec = recorded
    bad = rec.inject(1, args={"query": "zzz"})
    for _ in range(3):
        r = rp.replay(agent, bad)
        assert rp.failure_stage(r["steps"]) == {"step": 1, "tool": "search_documents", "why": "empty result"}
    assert rec.decisions[0]["args"] == {"query": "feat"}       # the good recording is unchanged


@pytest.mark.parametrize("step", [0, 3])
def test_inject_refuses_a_step_that_was_not_recorded(recorded, step):
    with pytest.raises(ValueError):
        recorded[2].inject(step, args={})


def test_a_changed_run_is_reported_not_hidden(recorded):
    agent, _, rec = recorded
    short = rp.Recording(rec.question, rec.decisions[:1], signature=rec.signature)
    out = rp.replay(agent, short)["replay"]
    assert out["exhausted"] and out["same_signature"] is False
    long = rp.Recording(rec.question, rec.decisions + [rec.decisions[0]])
    assert rp.replay(agent, long)["replay"]["unused"] == 1


# ─── a replay has no side effects ───────────────────────────────────────────
def test_replaying_an_escalation_or_an_email_touches_only_the_scratch_folder(tmp_path):
    index = RagIndex(np.zeros((1, 4), dtype=np.float32), [{"chunk_id": "g:p1:c0", "source": "G.pdf", "page_start": 1,
                                                          "page_end": 1, "text": "t"}], {"documents": ["G.pdf"]})
    agent = rp.replay_agent(index, Settings(use_fake=True), "better", tmp_path)
    assert agent.by_name["escalate_to_human"].log.db_path.parent == tmp_path
    assert agent.approvals.db_path.parent == tmp_path
    rec = rp.Recording("Email it", [{"kind": "route", "tool": "send_answer_email",
                                     "args": {"to": "compliance-team", "subject": "FEAT summary",
                                              "body": "Fairness, ethics and more."}}], "better")
    assert rp.replay(agent, rec)["stop_reason"] == "awaiting_approval"      # still needs a person
    assert not (tmp_path / "outbox.db").exists()


# ─── reading a run ──────────────────────────────────────────────────────────
def test_the_failure_stage_is_the_first_bad_step_not_the_last():
    ok = {"tool": "calculate", "status": "ok", "observation": "4"}
    blocked = {"tool": "get_passage_context", "status": "blocked", "observation": "[…]", "defense": "provenance"}
    down = {"tool": "search_documents", "status": "degraded", "observation": "failed"}
    assert rp.failure_stage([ok, blocked, down]) == {"step": 2, "tool": "get_passage_context", "why": "blocked by provenance"}
    assert rp.failure_stage([ok]) is None


def test_stalls_are_steps_with_no_new_passage(tmp_path):
    agent = graph([call("search_documents", query="a"), call("search_documents", query="more"),
                   call("search_documents", query="b"), Decision.answer("x")], tmp_path)
    steps = agent.run("q")["steps"]
    assert [p["new"] for p in rp.passages(steps)] == [2, 1, 0]
    assert rp.stalls(steps) == [3] and rp.failure_stage(steps) is None       # no error ever shows


def test_cost_by_tool_groups_and_sorts(recorded):
    rows = rp.cost_by_tool(recorded[2])
    assert rows == [("router", "calculate", 1, 0.0003), ("router", "search_documents", 1, 0.0002),
                    ("router", "final answer", 1, 0.0001)]


def test_the_trace_holds_no_corpus_text(recorded):
    text = rp.jsonl(recorded[1])
    assert "SECRET CORPUS TEXT" not in text and "guide:p1:c1" in text
    assert [json.loads(x)["step"] for x in text.splitlines()] == [1, 2, "end"]


def test_a_stored_row_becomes_a_recording(recorded):
    agent, r, _ = recorded
    row = {"id": "doc_9", "trace": r["steps"], "answer": r["answer"], "stop_reason": "final"}
    rec = rp.from_row(row, "lab", "base", "How many principles?")
    again = rp.replay(agent, rec)
    assert again["replay"]["same_signature"] and again["answer"] == r["answer"] and rec.source == "rows:lab/doc_9"
    looped = rp.from_row({**row, "stop_reason": "max_steps"}, "lab", "base", "q")
    assert all(d.get("tool") for d in looped.decisions)       # a run that never answered has no final decision
