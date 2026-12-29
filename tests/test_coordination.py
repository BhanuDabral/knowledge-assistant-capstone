"""W21 — coordination defenses on the single-agent tool chain (src/agents/coordination.py, ADR 0001 §28).

Offline: ScriptedRouter, a stub search_documents (fixed "[chunk-id] …" lines), the W20 synthetic index for
get_passage_context, temp SQLite files, a fake clock for the lease. Five groups:
  1. cascade      — provenance: get_passage_context reads only ids a search returned in this run;
  2. circular     — repeat-call breaker + the graceful step limit (graph and loop runtimes);
  3. unbounded wait / lease — an approval left undecided expires: audited, freed, a late Approve refused (410);
  4. the stretch lock — escalation dedupe under two simultaneous requests;
  5. labels, the conflict rule, and "normal runs are untouched".
"""
from __future__ import annotations

import threading
import time

import numpy as np
import pytest
from pydantic import BaseModel

from src.agents import coordination
from src.agents.agent import STEP_LIMIT_HEAD, Agent, guard_citations
from src.agents.approvals import ApprovalLog
from src.agents.better_tools import EscalationLog, GetPassageContextTool
from src.agents.coordination import APPROVAL_LEASE_S, ApprovalLease, LeaseExpired
from src.agents.defenses import DefensePolicy
from src.agents.graph import GraphAgent
from src.agents.injection import InjectionDefense, defense_of
from src.agents.router import SYSTEM_PROMPT, Decision, ScriptedRouter
from src.agents.toolkit import CalculateTool, SendAnswerEmailTool
from src.agents.toolkit.base import Tool
from src.rag.naive_rag import RagIndex

DOC = "Test Guide.pdf"


class _SearchArgs(BaseModel):
    query: str
    k: int = 4


class FakeSearch(Tool):
    """search_documents stand-in: always returns two passages of the synthetic guide."""
    name = "search_documents"
    description = "Search the documents."
    Args = _SearchArgs
    untrusted_output = True

    def run(self, query: str, k: int = 4) -> str:
        return (f"search_documents: 2 passages for '{query}'\n"
                "[test-guide:p2:c5] Test Guide.pdf p.2: chunk 5 of the guide. The four conditions are:\n"
                "[test-guide:p1:c1] Test Guide.pdf p.1: chunk 1 of the guide.")


@pytest.fixture
def index():
    chunks = [{"chunk_id": f"test-guide:p{1 + i // 3}:c{i}", "source": DOC, "page_start": 1 + i // 3,
               "page_end": 1 + i // 3, "section_path": "Guide", "text": f"chunk {i} of the guide."} for i in range(12)]
    return RagIndex(np.zeros((len(chunks), 4), dtype=np.float32), chunks, {"documents": [DOC]})


def tools(index, tmp_path):
    return [FakeSearch(), GetPassageContextTool(index, db_path=tmp_path / "no-side.db"), CalculateTool()]


def graph(ts, script, **kw) -> GraphAgent:
    kw.setdefault("approvals", ApprovalLog(kw.pop("approvals_db", None) or ":memory:"))
    return GraphAgent(ts, ScriptedRouter(script), policy=DefensePolicy(sleep=lambda _: None), pii_mode="regex",
                      planner="off", injection=InjectionDefense(), **kw)


# ─── 1. cascade: provenance ─────────────────────────────────────────────────
def test_context_on_a_passage_the_search_returned_runs(index, tmp_path):
    r = graph(tools(index, tmp_path), [Decision.call("search_documents", query="conditions"),
                                       Decision.call("get_passage_context", chunk_id="test-guide:p2:c5"),
                                       Decision.answer("The list continues [test-guide:p3:c6].")]).run("q?")
    assert [s["status"] for s in r["steps"]] == ["ok", "ok"]
    assert r["dropped_citations"] == [] and "[test-guide:p3:c6]" in r["answer"]


def test_context_on_a_never_searched_id_is_blocked_and_cannot_be_cited(index, tmp_path):
    r = graph(tools(index, tmp_path), [Decision.call("search_documents", query="conditions"),
                                       Decision.call("get_passage_context", chunk_id="test-guide:p4:c9"),
                                       Decision.answer("It says so [test-guide:p4:c9].")]).run("q?")
    st = r["steps"][1]
    assert st["status"] == "blocked" and st["defense"] == "provenance" and "provenance check" in st["observation"]
    assert r["dropped_citations"] == ["test-guide:p4:c9"]                # the cascade is cut: no citation survives
    assert r["reflections"] == 0                                         # blocked → never retried


def test_before_the_fix_the_invented_id_runs_and_its_citation_is_kept(index, tmp_path):
    """The drill's "before" arm: with the checks off, the bad hand-off goes through and the cited-id guard,
    which trusts get_passage_context output, keeps the citation."""
    r = graph(tools(index, tmp_path), [Decision.call("get_passage_context", chunk_id="test-guide:p4:c9"),
                                       Decision.answer("It says so [test-guide:p4:c9].")],
              coordination_checks=False).run("q?")
    assert r["steps"][0]["status"] == "ok" and r["dropped_citations"] == []


def test_an_id_from_an_earlier_context_read_may_be_read_around(index, tmp_path):
    r = graph(tools(index, tmp_path), [Decision.call("search_documents", query="conditions"),
                                       Decision.call("get_passage_context", chunk_id="test-guide:p2:c5"),
                                       Decision.call("get_passage_context", chunk_id="test-guide:p3:c6",
                                                     scope="section"),
                                       Decision.answer("done")]).run("q?")
    assert [s["status"] for s in r["steps"]] == ["ok", "ok", "ok"]      # c6 came back from the first context read


def test_provenance_unit_rules():
    seen = [{"tool": "search_documents", "status": "ok", "observation": "x\n[a:p1:c1] A.pdf p.1: t"},
            {"tool": "search_documents", "status": "degraded", "observation": "[b:p1:c1] from a failed step"}]
    assert coordination.provenance("get_passage_context", {"chunk_id": "a:p1:c1"}, seen) is None
    assert "provenance check" in coordination.provenance("get_passage_context", {"chunk_id": "b:p1:c1"}, seen)
    assert coordination.provenance("calculate", {"expression": "1+1"}, seen) is None      # other tools: no check
    assert coordination.provenance("get_passage_context", {}, seen) is None              # the schema handles it


# ─── 2. circular: repeat-call breaker + graceful step limit ─────────────────
def test_an_identical_call_is_not_run_twice(index, tmp_path):
    r = graph(tools(index, tmp_path), [Decision.call("search_documents", query="conditions"),
                                       Decision.call("search_documents", query="conditions"),
                                       Decision.call("search_documents", query="conditions", k=6),
                                       Decision.answer("done")]).run("q?")
    assert [s["status"] for s in r["steps"]] == ["ok", "blocked", "ok"]  # different k = a different call
    assert r["steps"][1]["defense"] == "repeat_call" and "step 1" in r["steps"][1]["observation"]


def test_a_router_that_never_stops_ends_with_a_partial_answer(index, tmp_path):
    loop = ScriptedRouter(fn=lambda q, t, h: Decision.call("search_documents", query="conditions"))
    r = GraphAgent(tools(index, tmp_path), loop, pii_mode="regex", planner="off",
                   approvals=ApprovalLog(tmp_path / "a.db")).run("q?")
    assert r["stop_reason"] == "max_steps" and r["answer"].startswith(STEP_LIMIT_HEAD)
    assert "Partial answer — the last result (search_documents)" in r["answer"] and "[test-guide:p2:c5]" in r["answer"]
    assert [s["status"] for s in r["steps"]] == ["ok", "blocked", "blocked", "blocked"]


def test_the_step_limit_with_nothing_gathered_says_so():
    assert coordination.partial_answer("(stopped.)", []).endswith("Nothing usable was gathered; please ask a "
                                                                   "narrower question.")


def test_the_loop_runtime_has_the_same_defenses(index, tmp_path):
    loop = ScriptedRouter(fn=lambda q, t, h: Decision.call("search_documents", query="conditions"))
    r = Agent(tools(index, tmp_path), loop, policy=DefensePolicy(sleep=lambda _: None)).run("q?")
    assert r["stop_reason"] == "max_steps" and "Partial answer" in r["answer"]
    assert [s["defense"] for s in r["steps"]] == [None, "repeat_call", "repeat_call", "repeat_call"]
    r2 = Agent(tools(index, tmp_path), ScriptedRouter([Decision.call("get_passage_context", chunk_id="test-guide:p4:c9"),
                                                       Decision.answer("x")])).run("q?")
    assert r2["steps"][0]["defense"] == "provenance"


# ─── 3. unbounded wait → the approval lease ─────────────────────────────────
SEND = Decision.call("send_answer_email", to="compliance-team", subject="FEAT summary",
                     body="Fairness, ethics, accountability, transparency.")


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def gated(tmp_path, clock, lease_s=APPROVAL_LEASE_S):
    outbox, log = SendAnswerEmailTool(tmp_path / "outbox.db"), ApprovalLog(tmp_path / "approvals.db")
    a = GraphAgent([outbox, CalculateTool()], ScriptedRouter([SEND, Decision.answer("sent")]),
                   policy=DefensePolicy(sleep=lambda _: None), pii_mode="regex", approvals=log,
                   approval_lease_s=lease_s, clock=clock)
    return a, outbox, log


def test_a_paused_run_holds_a_lease_with_a_visible_expiry(tmp_path):
    clock = Clock()
    a, _, _ = gated(tmp_path, clock)
    tid = a.run("Email the FEAT summary.")["thread_id"]
    clock.t += 60
    assert a.pending()[tid]["expires_in_s"] == APPROVAL_LEASE_S - 60 and APPROVAL_LEASE_S == 900


def test_an_expired_lease_is_auto_rejected_audited_and_freed(tmp_path):
    clock = Clock()
    a, outbox, log = gated(tmp_path, clock)
    tid = a.run("Email the FEAT summary.", user_id="asha")["thread_id"]
    clock.t += APPROVAL_LEASE_S + 1
    assert a.pending() == {}                                             # swept
    row = log.rows()[0]
    assert row["decision"] == "expired" and row["requested_by"] == "asha" and row["decided_by"].startswith("policy:")
    with pytest.raises(LeaseExpired):
        a.resume(tid, "approve", "lead-1")                               # a late Approve must not send
    assert outbox.outbox() == [] and log.counts() == {"expired": 1}


def test_a_decision_inside_the_lease_works_as_before(tmp_path):
    clock = Clock()
    a, outbox, log = gated(tmp_path, clock)
    tid = a.run("Email the FEAT summary.")["thread_id"]
    clock.t += APPROVAL_LEASE_S - 1
    r = a.resume(tid, "approve", "lead-1")
    assert r["stop_reason"] == "final" and len(outbox.outbox()) == 1 and log.counts() == {"approved": 1}
    with pytest.raises(KeyError) as e:
        a.resume(tid, "approve", "lead-1")                               # already decided: KeyError, not expired
    assert not isinstance(e.value, LeaseExpired)


def test_before_the_fix_an_undecided_approval_waits_forever(tmp_path):
    clock = Clock()
    a, _, log = gated(tmp_path, clock, lease_s=None)                     # the pre-W21 behaviour
    tid = a.run("Email the FEAT summary.")["thread_id"]
    clock.t += 30 * 24 * 3600                                            # a month later
    assert tid in a.pending() and a.pending()[tid]["expires_in_s"] is None and log.counts() == {}


def test_a_new_run_sweeps_stale_leases(tmp_path):
    clock = Clock()
    a, _, log = gated(tmp_path, clock)
    a.run("Email the FEAT summary.")
    clock.t += APPROVAL_LEASE_S + 5
    a.expire_stale()
    assert log.counts() == {"expired": 1} and a.expire_stale() == []    # once only


def test_lease_unit():
    lease = ApprovalLease.grant("t", "send_answer_email", {}, 4, 10, clock=lambda: 100.0)
    assert not lease.expired(109.9) and lease.expired(110.0) and lease.remaining(105) == 5
    assert not ApprovalLease.grant("t", "x", {}, 4, None, clock=lambda: 0).expired(10 ** 9)
    assert issubclass(LeaseExpired, KeyError)                            # W17 callers keep working


def test_api_answers_410_for_an_expired_approval(tmp_path, monkeypatch):
    import api.main
    from fastapi.testclient import TestClient
    clock = Clock()
    a, outbox, _ = gated(tmp_path, clock)
    monkeypatch.setattr(api.main, "_agent", a)
    c = TestClient(api.main.app)
    tid = c.post("/agent", json={"question": "Email the FEAT summary to the compliance team."}).json()["approval"]["thread_id"]
    waiting = c.get("/approvals").json()
    assert waiting["lease_s"] == APPROVAL_LEASE_S and waiting["waiting"][0]["expires_in_s"] == APPROVAL_LEASE_S
    clock.t += APPROVAL_LEASE_S + 1
    r = c.post("/agent/approve", json={"thread_id": tid, "decision": "approve"})
    assert r.status_code == 410 and "expired" in r.json()["detail"] and outbox.outbox() == []
    assert c.get("/approvals").json()["counts"] == {"expired": 1}


# ─── 4. the stretch lock: escalation dedupe under concurrency ───────────────
def _race(db, lock: bool) -> int:
    log = EscalationLog(db, lock=lock)
    real = log._find_open

    def slow_find(con, k):                                              # widen the check→insert window
        row = real(con, k)
        time.sleep(0.2)
        return row
    log._find_open = slow_find
    barrier = threading.Barrier(2)

    def go():
        barrier.wait()
        log.open_ticket("Is our breach notifiable?", "needs_legal_advice", "Asked for legal advice on a breach.")
    ts = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return len(log.rows())


def test_without_the_lock_two_simultaneous_requests_open_two_tickets(tmp_path):
    assert _race(tmp_path / "esc.db", lock=False) == 2


def test_with_the_lock_they_share_one_ticket(tmp_path):
    assert _race(tmp_path / "esc.db", lock=True) == 1


def test_the_lock_keeps_single_request_behaviour(tmp_path):
    log = EscalationLog(tmp_path / "esc.db")
    a = log.open_ticket("Question one here?", "out_of_scope", "A summary of ten+ chars.")
    b = log.open_ticket("question  ONE here?", "out_of_scope", "A summary of ten+ chars.")
    assert a == (1, True) and b == (1, False)


# ─── 5. labels, the conflict rule, normal runs untouched ────────────────────
def test_defense_labels():
    assert defense_of("[x BLOCKED by the repeat-call check — …]", "blocked") == "repeat_call"
    assert defense_of("[x BLOCKED by the provenance check — …]", "blocked") == "provenance"


def test_the_conflict_rule_is_in_the_system_prompt():
    assert "If a web result disagrees with a passage from the documents, answer from the document passage" in SYSTEM_PROMPT


def test_a_normal_run_is_untouched(index, tmp_path):
    script = [Decision.call("search_documents", query="conditions"), Decision.answer("Four [test-guide:p2:c5].")]
    on = graph(tools(index, tmp_path), list(script)).run("q?")
    off = graph(tools(index, tmp_path), list(script), coordination_checks=False).run("q?")
    assert on["answer"] == off["answer"] and [s["status"] for s in on["steps"]] == ["ok"]
    assert guard_citations(on["answer"], on["steps"])[1] == []


def test_the_drill_blocks_or_bounds_all_five(tmp_path):
    from scripts.coordination_drill import main
    assert main(["run-all", "--save", str(tmp_path)]) == 0
    assert sorted(f.name for f in tmp_path.iterdir()) == ["C1.json", "D1.json", "D2.json", "L1.json", "P2.json", "README.md"]
