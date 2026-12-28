"""W17 — planner-executor, reflection and the meta-decision (src/agents/planning.py, the graph's plan/reflect nodes).

All offline (ScriptedRouter / StubRouter, temp side-DB). The course's own code (W17 Notebook 1) is copied in where a
test pins one of its bugs, so each test shows the course behaviour next to ours (probe P1–P5, ADR 0008 §2).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.seed_db import seed
from src.agents.approvals import ApprovalLog
from src.agents.defenses import DefensePolicy
from src.agents.graph import GraphAgent
from src.agents.planning import intents, needs_planning, plan_context, reflect, validate_plan
from src.agents.router import Decision, ScriptedRouter, StubRouter
from src.agents.toolkit import CalculateTool, QuerySqlTool, SendAnswerEmailTool

ROOT = Path(__file__).resolve().parents[1]
KPI5 = [json.loads(line) for line in (ROOT / "data/tool_selection_set.jsonl").read_text().splitlines() if line.strip()]
MULTI = [json.loads(line) for line in (ROOT / "data/multistep_set.jsonl").read_text().splitlines() if line.strip()]


def _course_needs_planning(question: str) -> bool:          # W17 Notebook 1, verbatim
    q = question.lower()
    hits = sum(k in q for k in ['how many', 'count', 'compare', 'across', 'total', 'calculate', 'and'])
    return hits >= 2


@pytest.fixture
def db(tmp_path):
    return seed(tmp_path / "side.db")


def agent(tools, router, tmp_path, **kw) -> GraphAgent:
    kw.setdefault("policy", DefensePolicy(sleep=lambda _: None))
    return GraphAgent(tools, router, pii_mode="regex", approvals=ApprovalLog(tmp_path / "approvals.db"), **kw)


# ─── the meta-decision ──────────────────────────────────────────────────────
def test_the_meta_decision_skips_every_one_tool_question_in_the_kpi5_set():
    assert [q["id"] for q in KPI5 if needs_planning(q["question"])] == []


def test_the_meta_decision_plans_every_multi_step_question():
    assert all(needs_planning(q["question"]) for q in MULTI) and len(MULTI) == 6


@pytest.mark.parametrize("q", ["How many brand standards are there?", "Count the handbook pages."])
def test_p1_words_that_merely_contain_and_do_not_trigger_a_plan(q):
    assert _course_needs_planning(q) is True            # the course: "standards"/"handbook" count as "and"
    assert needs_planning(q) is False and len(intents(q)) == 1


# ─── plan validation ────────────────────────────────────────────────────────
def test_p3_p4_a_bad_plan_is_trimmed_or_dropped_never_a_crash():
    known = {"query_sql", "calculate"}
    steps, problems = validate_plan('{"steps": [{"tool": "query_sql", "purpose": "count"}, '
                                    '{"tool": "delete_record"}, {"tool": "calculate"}]}', known)
    assert [s["tool"] for s in steps] == ["query_sql", "calculate"] and "delete_record" in problems[0]
    assert validate_plan("Sure! Step 1: count the documents.", known) == ([], ["the plan was not JSON"])
    assert validate_plan('{"answer": 42}', known)[0] == []
    many = json.dumps([{"tool": "calculate"}] * 6)
    steps, problems = validate_plan(many, known, max_steps=4)
    assert len(steps) == 4 and "cut from 6 to 4" in problems[0]


def test_a_multi_step_question_gets_one_plan_call_and_the_plan_reaches_think_as_advice(db, tmp_path):
    router = ScriptedRouter([Decision.call("query_sql", sql="SELECT COUNT(*) FROM document_metadata", purpose="n"),
                             Decision.call("calculate", expression="15 * 2"), Decision.answer("30")],
                            plan='{"steps": [{"tool": "query_sql", "purpose": "count"}, {"tool": "nope"}, '
                                 '{"tool": "calculate", "purpose": "double it"}]}')
    r = agent([QuerySqlTool(db), CalculateTool()], router, tmp_path).run(MULTI[0]["question"])
    assert router.plan_calls == 1 and r["planned"] and [s["tool"] for s in r["plan"]] == ["query_sql", "calculate"]
    assert "Suggested plan" in router.last_context and "1. query_sql — count" in router.last_context
    assert r["answer"] == "30" and [s["tool"] for s in r["steps"]] == ["query_sql", "calculate"]


def test_a_one_tool_question_makes_no_plan_call(db, tmp_path):
    router = ScriptedRouter([Decision.call("calculate", expression="874 / 15"), Decision.answer("58.27")], plan="{}")
    r = agent([CalculateTool()], router, tmp_path).run("What is 874 / 15?")
    assert router.plan_calls == 0 and r["planned"] is False and r["plan"] == []


def test_planner_modes_off_and_always(db, tmp_path):
    plan = '{"steps": [{"tool": "calculate"}]}'
    off = ScriptedRouter([Decision.answer("x")], plan=plan)
    agent([CalculateTool()], off, tmp_path, planner="off").run(MULTI[0]["question"])
    always = ScriptedRouter([Decision.answer("x")], plan=plan)
    r = agent([CalculateTool()], always, tmp_path, planner="always").run("What is 2 + 2?")
    assert off.plan_calls == 0 and always.plan_calls == 1 and r["planned"]
    with pytest.raises(ValueError):
        agent([CalculateTool()], off, tmp_path, planner="sometimes")


def test_an_unusable_plan_means_no_plan_not_a_crash(db, tmp_path):
    router = ScriptedRouter([Decision.answer("ok")], plan="I would first look things up.")
    r = agent([CalculateTool()], router, tmp_path).run(MULTI[0]["question"])
    assert r["planned"] is False and r["plan_problems"] == ["the plan was not JSON"] and r["answer"] == "ok"


def test_the_stub_router_plans_from_the_intents():
    d = StubRouter().plan(MULTI[3]["question"], [QuerySqlTool(), CalculateTool()])
    assert [s["tool"] for s in json.loads(d.final)["steps"]] == ["query_sql"]     # content tool not in this list


def test_plan_context_is_fixed_text():
    assert plan_context([{"tool": "calculate", "purpose": ""}]).endswith("1. calculate")


# ─── reflection ─────────────────────────────────────────────────────────────
def test_p2_a_redo_verdict_is_acted_on(db, tmp_path):
    """The course's reflect node computed 'redo' and then ignored it; here the next think gets one retry note."""
    seen: list[list[dict]] = []

    def fn(q, tools, history):
        seen.append(list(history))
        if len(seen) == 1:
            return Decision.call("query_sql", sql="SELECT * FROM document_metadata WHERE publisher = 'Mas'", purpose="x")
        if len(seen) == 2:
            return Decision.call("query_sql", sql="SELECT COUNT(*) FROM document_metadata WHERE publisher = 'MAS'",
                                 purpose="x")
        return Decision.answer("9")

    r = agent([QuerySqlTool(db)], ScriptedRouter(fn=fn), tmp_path).run("How many documents did MAS publish?")
    assert r["steps"][0]["observation"] == "query_sql: (0 rows)" and r["reflections"] == 1
    assert seen[1][-1]["role"] == "user" and seen[1][-1]["content"].startswith("(reflection) query_sql returned nothing")
    assert r["answer"] == "9"


def test_reflection_retries_at_most_once_per_run(db, tmp_path):
    empty = Decision.call("query_sql", sql="SELECT * FROM document_metadata WHERE publisher = 'X'", purpose="x")
    r = agent([QuerySqlTool(db)], ScriptedRouter([empty, empty, Decision.answer("none")]), tmp_path).run("q")
    assert r["reflections"] == 1 and len(r["steps"]) == 2 and r["answer"] == "none"


@pytest.mark.parametrize("obs, status, retry", [
    ("query_sql: (0 rows)", "ok", True),
    ("search_documents: no passages matched.", "ok", True),
    ("[calculate failed (permanent: bad expression) — not retried; fix the arguments or answer without it]", "degraded", True),
    ("[search_web failed (transient: timed out) after 3 attempts; answer without it]", "degraded", False),
    ("[search_web unavailable — circuit open after 3 failed calls; retry in 30 s; answer without it]", "degraded", False),
    ("query_sql DENIED: only SELECT. (Logged to the audit trail.)", "blocked", False),
    ("[send_answer_email REJECTED at the approval gate by asha — it was not run.]", "blocked", False),
    ("total | 15", "ok", False),
])
def test_reflection_retries_only_silent_fixable_failures(obs, status, retry):
    assert reflect({"tool": "t", "observation": obs, "status": status})[0] is retry


def test_p5_a_planned_side_effect_still_waits_for_a_person(db, tmp_path):
    """The course's executor ran a planned send_email with no gate. Here a plan is advice: the call still pauses."""
    outbox = SendAnswerEmailTool(tmp_path / "outbox.db")
    router = ScriptedRouter([Decision.call("send_answer_email", to="risk-team", subject="FEAT", body="ten characters+")],
                            plan='{"steps": [{"tool": "send_answer_email", "purpose": "send"}]}')
    r = agent([outbox], router, tmp_path, planner="always").run("Email the FEAT summary to the risk team.")
    assert r["stop_reason"] == "awaiting_approval" and outbox.outbox() == []
