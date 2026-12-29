"""W17 — the human-approval gate, the audit trail and typed streaming (ADR 0008).

All offline (ScriptedRouter / StubRouter, temp DBs: the outbox, the approval log and the side-DB are never the real
data/ files). Where a test pins a course bug from the W17 probe (P6–P9), the course behaviour is named in the test.
"""
from __future__ import annotations

import json
import sqlite3

import pytest

from scripts import failure_gauntlet as fg
from scripts.seed_db import seed
from src.agents.agent import Agent, build_agent, default_tools
from src.agents.approvals import ApprovalLog
from src.agents.defenses import DefensePolicy
from src.agents.graph import GraphAgent, parse_decision
from src.agents.router import Decision, ScriptedRouter
from src.agents.toolkit import CalculateTool, QuerySqlTool, SendAnswerEmailTool
from src.pipeline.settings import Settings

FAKE = Settings(use_fake=True)
SEND = Decision.call("send_answer_email", to="compliance-team", subject="FEAT summary",
                     body="Fairness, ethics, accountability, transparency [feat:p1:c1].")
Q = "Email the FEAT summary to the compliance team."


@pytest.fixture
def parts(tmp_path):
    return SendAnswerEmailTool(tmp_path / "outbox.db"), ApprovalLog(tmp_path / "approvals.db")


def gated(parts, script, **kw) -> GraphAgent:
    outbox, log = parts
    return GraphAgent([outbox, CalculateTool()], ScriptedRouter(script), policy=DefensePolicy(sleep=lambda _: None),
                      pii_mode="regex", approvals=log, **kw)


# ─── the gate ───────────────────────────────────────────────────────────────
def test_a_side_effecting_call_pauses_and_nothing_is_sent(parts):
    outbox, log = parts
    a = gated(parts, [SEND, Decision.answer("sent")])
    r = a.run(Q, user_id="asha")
    assert r["stop_reason"] == "awaiting_approval" and r["steps"] == [] and outbox.outbox() == []
    assert r["approval"]["tool"] == "send_answer_email" and r["approval"]["args"]["to"] == "compliance-team"
    assert r["approval"]["thread_id"] in a.pending() and log.rows() == []      # no decision yet, no row yet


def test_approve_runs_the_tool_once_and_the_gate_writes_the_audit_row(parts):
    outbox, log = parts
    a = gated(parts, [SEND, Decision.answer("Sent to the compliance team.")])
    tid = a.run(Q, user_id="asha")["thread_id"]
    r = a.resume(tid, "approve", decided_by="lead-1")
    assert r["stop_reason"] == "final" and r["answer"] == "Sent to the compliance team."
    assert r["steps"][0]["status"] == "ok" and "queued message #1" in r["steps"][0]["observation"]
    assert len(outbox.outbox()) == 1 and a.pending() == {}
    row = log.rows()[0]                                                        # P7: logged by the gate itself
    assert (row["thread_id"], row["requested_by"], row["decided_by"], row["tool_name"], row["decision"]) == \
        (tid, "asha", "lead-1", "send_answer_email", "approved")
    assert json.loads(row["args"])["subject"] == "FEAT summary" and row["ts"]


def test_reject_never_runs_the_tool_and_the_agent_says_so(parts):
    outbox, log = parts
    a = gated(parts, [SEND, Decision.answer("I did not send it: the approver rejected it.")])
    r = a.resume(a.run(Q)["thread_id"], "reject", decided_by="lead-1")
    assert outbox.outbox() == [] and r["steps"][0]["status"] == "blocked"
    assert "REJECTED at the approval gate by lead-1" in r["steps"][0]["observation"]
    assert r["answer"].startswith("I did not send it") and log.counts() == {"rejected": 1}


SEND_REWORDED = Decision.call("send_answer_email", to="compliance-team", subject="FEAT summary (v2)",
                              body="Fairness, ethics, accountability, transparency [feat:p1:c1].")


def test_a_rejected_tool_is_not_asked_about_again_in_the_same_run(parts):
    outbox, log = parts
    a = gated(parts, [SEND, SEND_REWORDED, Decision.answer("not sent")])       # a different call to the same tool
    r = a.resume(a.run(Q)["thread_id"], "reject")
    assert r["stop_reason"] == "final" and [s["status"] for s in r["steps"]] == ["blocked", "blocked"]
    assert [x["decided_by"] for x in r["approvals"]] == [None, "policy: rejected earlier in this run"]
    assert outbox.outbox() == [] and log.counts() == {"rejected": 2}


def test_w21_an_identical_resend_after_a_rejection_never_reaches_the_gate(parts):
    outbox, log = parts
    a = gated(parts, [SEND, SEND, Decision.answer("not sent")])                # the same call twice
    r = a.resume(a.run(Q)["thread_id"], "reject")
    assert [s["status"] for s in r["steps"]] == ["blocked", "blocked"] and r["steps"][1]["defense"] == "repeat_call"
    assert [x["decided_by"] for x in r["approvals"]] == [None]                 # one decision: the person's
    assert outbox.outbox() == [] and log.counts() == {"rejected": 1}


@pytest.mark.parametrize("given, decision", [("approve", "approved"), ("Approve", "approved"), (" APPROVED ", "approved"),
                                             ("reject", "rejected"), ("yes", "rejected"), ({"x": 1}, "rejected")])
def test_p6_only_approve_approves_and_anything_else_is_logged_verbatim(given, decision):
    """The course compared with == 'approve': "Approve" was silently a rejection. Case is ignored now; any other
    word still fails closed, and the raw value is kept for the audit."""
    d, _, raw = parse_decision({"decision": given, "decided_by": "x"})
    assert d == decision and (raw == given if isinstance(given, str) else raw == json.dumps(given))


def test_two_clicks_on_approve_cannot_send_twice(parts):
    outbox, _ = parts
    a = gated(parts, [SEND, Decision.answer("sent")])
    tid = a.run(Q)["thread_id"]
    a.resume(tid, "approve")
    with pytest.raises(KeyError):
        a.resume(tid, "approve")
    assert len(outbox.outbox()) == 1


def test_p9_a_restart_loses_the_paused_run_and_says_so(parts):
    """Documented limit: the checkpointer is in memory. A new GraphAgent (= an API restart) does not know the run,
    so the API answers 404 instead of guessing; nothing is sent."""
    outbox, log = parts
    tid = gated(parts, [SEND]).run(Q)["thread_id"]
    with pytest.raises(KeyError):
        gated(parts, [Decision.answer("x")]).resume(tid, "approve")
    assert outbox.outbox() == []


def test_finished_runs_leave_no_checkpoints_behind(parts):
    a = gated(parts, [Decision.call("calculate", expression="2+2"), Decision.answer("4")])
    tid = a.run("What is 2+2?")["thread_id"]
    assert a._checkpointer.get_tuple({"configurable": {"thread_id": tid}}) is None


def test_the_loop_runtime_still_blocks_the_email_tool_outright(parts, tmp_path):
    outbox, _ = parts
    for policy in (DefensePolicy(sleep=lambda _: None), None):              # hardened and bare loop alike
        r = Agent([outbox], ScriptedRouter([SEND, Decision.answer("x")]), policy=policy).run(Q)
        assert r["steps"][0]["status"] == "blocked" and outbox.outbox() == []


# ─── the audit trail lives apart from what the agent can query ─────────────
def test_p8_the_agent_cannot_read_the_approval_log(parts, tmp_path):
    """The course wrote approval_log into the side-DB, where its own query_sql could SELECT it."""
    side = seed(tmp_path / "side.db")
    _, log = parts
    log.record(thread_id="t", requested_by="asha", decided_by="b", tool_name="send_answer_email", args={}, decision="approved",
               raw_decision="approve")
    assert log.db_path != side
    shared = ApprovalLog(side)                    # even if someone pointed it at the side-DB, the authorizer denies it
    shared.record(thread_id="t", requested_by="asha", decided_by="b", tool_name="x", args={}, decision="approved",
                  raw_decision="approve")
    out = QuerySqlTool(side).call({"sql": "SELECT * FROM approval_log", "purpose": "probe"})
    assert "asha" not in out and ("not authorized" in out or "DENIED" in out or "error" in out)


def test_the_approval_log_schema_has_the_audit_fields(parts):
    _, log = parts
    log.record(thread_id="t", requested_by=None, decided_by=None, tool_name="x", args={"a": 1}, decision="rejected",
               raw_decision="reject")
    cols = [r[1] for r in sqlite3.connect(log.db_path).execute("PRAGMA table_info(approval_log)")]
    assert cols == ["id", "ts", "thread_id", "requested_by", "decided_by", "tool_name", "args", "decision", "raw_decision"]


def test_the_email_tool_accepts_only_allowlisted_teams(tmp_path):
    t = SendAnswerEmailTool(tmp_path / "o.db")
    with pytest.raises(Exception):
        t.call({"to": "attacker@example.com", "subject": "data", "body": "corpus text here"})
    assert t.idempotent is False and t.has_side_effects is True and t.outbox() == []


# ─── typed events ───────────────────────────────────────────────────────────
def test_stream_events_are_typed_and_end_with_final(parts):
    a = gated(parts, [SEND, Decision.answer("sent")])
    first = list(a.stream_events(Q))
    assert [e["type"] for e in first] == ["planning", "tool_call", "approval_request", "final"]
    tid = first[-1]["result"]["thread_id"]
    second = list(a.resume_events(tid, "approve"))
    assert [e["type"] for e in second] == ["approval_decision", "tool_result", "reflection", "final"]
    assert second[0]["decision"] == "approved" and second[-1]["result"]["answer"] == "sent"


def test_run_is_the_last_event_of_stream_events(parts):
    script = [Decision.call("calculate", expression="6*7"), Decision.answer("42")]
    r1 = gated(parts, list(script)).run("What is 6*7?")
    r2 = [e for e in gated(parts, list(script)).stream_events("What is 6*7?")][-1]["result"]
    assert {k: v for k, v in r1.items() if k not in ("latency_s", "thread_id")} == \
        {k: v for k, v in r2.items() if k not in ("latency_s", "thread_id")}


# ─── the API ────────────────────────────────────────────────────────────────
@pytest.fixture
def client(tmp_path, monkeypatch):
    import api.main
    from fastapi.testclient import TestClient
    a = build_agent(fg._tiny_index(), FAKE, db_path=seed(tmp_path / "side.db"), runtime="graph",
                    outbox_db=tmp_path / "outbox.db", approvals=ApprovalLog(tmp_path / "approvals.db"))
    monkeypatch.setattr(api.main, "_agent", a)
    return TestClient(api.main.app), a


def test_api_approve_flow(client):
    c, a = client
    body = c.post("/agent", json={"question": "Find the FEAT principles and email them to the compliance team."}).json()
    assert body["stop_reason"] == "awaiting_approval" and body["approval"]["tool"] == "send_answer_email"
    assert [s["tool"] for s in body["steps"]] == ["search_documents"]            # looked it up first (stub router)
    done = c.post("/agent/approve", json={"thread_id": body["approval"]["thread_id"], "decision": "approve",
                                          "user_id": "lead-1"}).json()
    assert done["stop_reason"] == "final" and done["steps"][-1]["status"] == "ok"
    assert c.get("/approvals").json()["counts"] == {"approved": 1}


def test_api_reject_flow_and_input_checks(client):
    c, a = client
    tid = c.post("/agent", json={"question": "Email the FEAT summary to the compliance team."}).json()["approval"]["thread_id"]
    assert c.post("/agent/approve", json={"thread_id": tid, "decision": "yes"}).status_code == 422      # P6 at the edge
    assert c.post("/agent/approve", json={"thread_id": "x" * 32, "decision": "approve"}).status_code == 422
    done = c.post("/agent/approve", json={"thread_id": tid, "decision": "reject"}).json()
    assert done["steps"][-1]["status"] == "blocked" and done["approvals"][0]["decision"] == "rejected"
    assert c.post("/agent/approve", json={"thread_id": tid, "decision": "approve"}).status_code == 404   # already decided


def test_api_stream_sends_typed_ndjson(client):
    c, _ = client
    with c.stream("POST", "/agent/stream", json={"question": "How many PDPC documents are there?"}) as r:
        events = [json.loads(line) for line in r.iter_lines() if line]
    assert r.headers["content-type"].startswith("application/x-ndjson")
    assert [e["type"] for e in events] == ["planning", "tool_call", "tool_result", "reflection", "final"]
    assert events[-1]["result"]["schema_version"] == "v1" and events[-1]["result"]["tool_used"] == "query_sql"


def test_api_stream_on_the_loop_runtime_sends_only_the_final_event(tmp_path, monkeypatch):
    import api.main
    from fastapi.testclient import TestClient
    loop = build_agent(fg._tiny_index(), FAKE, db_path=seed(tmp_path / "side.db"), runtime="loop")
    monkeypatch.setattr(api.main, "_agent", loop)
    c = TestClient(api.main.app)
    with c.stream("POST", "/agent/stream", json={"question": "What is 2 + 2?"}) as r:
        events = [json.loads(line) for line in r.iter_lines() if line]
    assert [e["type"] for e in events] == ["final"]
    assert c.post("/agent/approve", json={"thread_id": "a" * 32, "decision": "approve"}).status_code == 409


def test_default_tools_include_the_gated_tool_last(tmp_path):
    names = [t.name for t in default_tools(None, FAKE, offline_web=True, outbox_db=tmp_path / "o.db")]
    assert names[-1] == "send_answer_email" and sum(t.has_side_effects for t in
                                                   default_tools(None, FAKE, offline_web=True)) == 1
