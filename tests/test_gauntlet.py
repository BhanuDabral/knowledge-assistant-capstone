"""W14 — the hardened agent, tested by mocking the LLM at three levels (unit · integration · end-to-end).

Unit tests of the defenses themselves are in tests/test_defenses.py. Here: the loop with a ScriptedRouter
(integration), typed tool errors reaching the policy, the cited-id guard, the API, and the failure gauntlet
(end-to-end). All offline: fake embeddings, a temp side-DB, no sleeps.
"""
from __future__ import annotations

import json
import sqlite3

import pytest

from scripts import failure_gauntlet as fg
from scripts.seed_db import seed
from src.agents.agent import Agent, build_agent, default_tools, guard_citations
from src.agents.defenses import DefensePolicy, TransientError
from src.agents.router import Decision, ScriptedRouter
from src.agents.toolkit import QuerySqlTool
from src.pipeline.settings import Settings

FAKE = Settings(use_fake=True)
NO_SLEEP = lambda _: None  # noqa: E731


@pytest.fixture(scope="module")
def index():
    return fg._tiny_index()


@pytest.fixture
def db(tmp_path):
    return seed(tmp_path / "side.db")


def agent(index, db, script=None, fn=None, policy=True):
    tools = default_tools(index, FAKE, offline_web=True, db_path=db)
    return Agent(tools, ScriptedRouter(script, fn), policy=DefensePolicy(sleep=NO_SLEEP) if policy else None)


# ─── integration: the loop with a scripted mock LLM ─────────────────────────
def test_loop_runs_a_tool_then_answers(index, db):
    r = agent(index, db, [Decision.call("calculate", expression="2 + 2"), Decision.answer("It is 4.")]).run("2 + 2?")
    assert r["steps"][0]["tool"] == "calculate" and r["steps"][0]["status"] == "ok" and r["answer"] == "It is 4."
    assert r["stop_reason"] == "final" and not r["stopped"]


def test_retry_then_fail_degrades_and_the_loop_still_answers(index, db):
    flaky = fg.FlakyIndex(index, TimeoutError("qdrant timed out"), times=99)
    r = agent(flaky, db, [Decision.call("search_documents", query="FEAT"), Decision.answer("Search is down.")]).run("q")
    step = r["steps"][0]
    assert step["status"] == "degraded" and "after 3 attempts" in step["observation"] and flaky.calls == 3
    assert r["answer"] == "Search is down."


def test_the_step_budget_fires_on_a_runaway_model(index, db):
    a = agent(index, db, fn=lambda q, t, h: Decision.call("calculate", expression="1 + 1"))
    r = a.run("loop", max_steps=4)
    assert r["stop_reason"] == "max_steps" and r["stopped"] and len(r["steps"]) == 4 and a.router.calls == 4


# ─── typed tool errors reach the policy ─────────────────────────────────────
def test_a_search_timeout_is_retried_and_recovers(index, db):
    flaky = fg.FlakyIndex(index, TimeoutError("blip"), times=1)
    r = agent(flaky, db, [Decision.call("search_documents", query="FEAT"), Decision.answer("ok")]).run("q")
    assert r["steps"][0]["status"] == "ok" and flaky.calls == 2


def test_an_openai_style_429_is_classified_as_rate_limited():
    from src.agents.defenses import RateLimited
    from src.agents.toolkit.search_documents import as_failure

    class RateLimitError(Exception):
        status_code = 429

    class AuthenticationError(Exception):
        status_code = 401

    assert isinstance(as_failure(RateLimitError("slow down")), RateLimited)
    assert isinstance(as_failure(type("APITimeoutError", (Exception,), {})("t")), TransientError)
    assert not isinstance(as_failure(AuthenticationError("bad key")), TransientError)


def test_a_locked_side_db_is_transient(db, monkeypatch):
    def locked(self):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(QuerySqlTool, "_read_only_connection", locked)
    with pytest.raises(TransientError):
        QuerySqlTool(db).call({"sql": "SELECT COUNT(*) FROM document_metadata"})


def test_the_bare_loop_reports_a_failure_instead_of_surviving_it(index, db):
    flaky = fg.FlakyIndex(index, TimeoutError("blip"), times=1)
    r = agent(flaky, db, [Decision.call("search_documents", query="FEAT"), Decision.answer("x")], policy=False).run("q")
    assert r["steps"][0]["status"] == "degraded" and flaky.calls == 1          # no retry without the policy


# ─── silent failures: the cited-id guard ────────────────────────────────────
def test_cited_id_guard_drops_only_ids_that_were_not_retrieved():
    steps = [{"tool": "search_documents", "status": "ok",
              "observation": "search_documents: 1 passages for 'x'\n[feat:p1:c0] feat.txt p.1: FEAT …"}]
    answer, dropped = guard_citations("A [feat:p1:c0] and B [made-up:p9:c99].", steps)
    assert dropped == ["made-up:p9:c99"] and "[feat:p1:c0]" in answer and "[made-up:p9:c99]" not in answer
    assert "Removed a citation" in answer
    assert guard_citations("No citations here [web:news].", steps) == ("No citations here [web:news].", [])


def test_ids_from_a_failed_search_do_not_count_as_retrieved():
    steps = [{"tool": "search_documents", "status": "degraded", "observation": "[feat:p1:c0] looks like a line"}]
    assert guard_citations("A [feat:p1:c0].", steps)[1] == ["feat:p1:c0"]


def test_cited_id_guard_also_catches_ids_written_as_a_list():
    # found by the live check (w14-live-1, L1): gpt-4o-mini wrote "[source: chunk ids: a, b]", which the
    # one-id-per-bracket pattern did not see — so a made-up id in that form slipped past the guard
    steps = [{"tool": "search_documents", "status": "ok",
              "observation": "search_documents: 1 passages for 'x'\n[feat:p1:c0] feat.txt p.1: FEAT …"}]
    for text in ("FEAT [source: chunk ids: feat:p1:c0, made-up:p9:c99].",
                 "FEAT [source: chunk ids: made-up:p9:c99, feat:p1:c0].",
                 "FEAT (see made-up:p9:c99)."):
        answer, dropped = guard_citations(text, steps)
        assert dropped == ["made-up:p9:c99"], text
        assert "made-up:p9:c99" not in answer.split("\n\n(Removed")[0], answer
        assert ("feat:p1:c0" in answer) == ("feat:p1:c0" in text)
    kept = "FEAT [source: chunk ids: feat:p1:c0]."
    assert guard_citations(kept, steps) == (kept, [])


# ─── end-to-end: the gauntlet ───────────────────────────────────────────────
def test_every_gauntlet_scenario_survives():
    for sc in fg.SCENARIOS:
        _, ok, _ = fg.run_scenario(sc)
        assert ok, sc.id


def test_without_the_policy_the_transient_and_cascading_scenarios_fail():
    """Negative control: the survival checks really depend on the defenses."""
    for sid in ("S1", "S4"):
        sc = fg._BY_ID[sid]
        w = sc.build()
        w.agent.policy = None
        r = w.agent.run(w.question, max_steps=w.max_steps)
        assert not sc.survived(r, w), sid


def test_grade_and_traces(tmp_path, capsys):
    assert fg.cmd_grade("S6", "control") == 0 and fg.cmd_grade("S6", "transient") == 1
    assert fg.cmd_grade("S1", "not-a-category") == 1
    assert fg.cmd_run_all(save=tmp_path) == 0
    trace = json.loads((tmp_path / "S5.json").read_text())
    assert trace["survived"] and trace["steps"][0]["status"] == "blocked" and "category" not in trace
    assert "failure_survival_rate: 5/5" in capsys.readouterr().out


# ─── the API reports each step's status and the stop reason ─────────────────
def test_agent_endpoint_returns_status_and_stop_reason(index, db, monkeypatch):
    import api.main
    from fastapi.testclient import TestClient
    monkeypatch.setattr(api.main, "_agent", build_agent(index, FAKE, db_path=db))
    body = TestClient(api.main.app).post("/agent", json={"question": "How much is 15% of 200?"}).json()
    assert body["steps"][0]["status"] == "ok" and body["stop_reason"] == "final" and body["dropped_citations"] == []
