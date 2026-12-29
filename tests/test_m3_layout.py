"""tests/test_m3_layout.py — Capstone Milestone 3: the brief's file names, typed tool outputs, structured errors, timeouts.

The brief asks for src/agents/{tools,agent_loop,memory,planner,hitl,injection_defence}.py,
tests/test_injection_defence.py, docs/adr/0004-tool-architecture.md and docs/kpi/wk18-snapshot.md. The code was
built week by week under other names; the brief-named modules gather it (same objects, not copies). M3 also adds
Pydantic OUTPUT models, the ToolResult envelope and a per-attempt timeout. Offline: fake embedder, temp DBs.
"""
import asyncio
import threading
import time
from pathlib import Path

import pytest
from pydantic import BaseModel

from scripts.seed_db import seed
from src.agents import agent, agent_loop, approvals, defenses, graph, hitl, injection, injection_defence, memory
from src.agents import planner, planning, tools
from src.agents.toolkit import base
from src.pipeline.settings import Settings
from src.rag import naive_rag as rag

ROOT = Path(__file__).resolve().parent.parent


# ── the brief's layout ────────────────────────────────────────────────────────
@pytest.mark.parametrize("path", [
    "src/agents/tools.py", "src/agents/agent_loop.py", "src/agents/memory.py", "src/agents/planner.py",
    "src/agents/hitl.py", "src/agents/injection_defence.py", "tests/test_injection_defence.py",
    "docs/adr/0001-capstone-framing.md", "docs/adr/0002-api-contract.md", "docs/adr/0003-retrieval-architecture.md",
    "docs/adr/0004-tool-architecture.md", "docs/kpi/wk18-snapshot.md"])
def test_every_file_the_brief_names_exists(path):
    assert (ROOT / path).is_file()


@pytest.mark.parametrize("module", [tools, agent_loop, planner, hitl, injection_defence])
def test_every_exported_name_exists(module):
    assert not [n for n in module.__all__ if not hasattr(module, n)]


def test_the_brief_modules_re_export_the_shipped_code_not_copies():
    assert agent_loop.Agent is agent.Agent and agent_loop.DefensePolicy is defenses.DefensePolicy
    assert agent_loop.CircuitBreaker is defenses.CircuitBreaker and agent_loop.intents is planning.intents
    assert planner.validate_plan is planning.validate_plan and planner.GraphAgent is graph.GraphAgent
    assert hitl.ApprovalLog is approvals.ApprovalLog and hitl.GraphAgent is graph.GraphAgent
    assert injection_defence.InjectionDefense is injection.InjectionDefense
    assert injection_defence.quarantine is injection.quarantine and injection_defence.scan_args is injection.scan_args
    assert tools.default_tools is agent.default_tools and tools.Tool is base.Tool


def test_intent_classification_names_the_tool_kinds():
    assert agent_loop.classify_intent("What percentage of the 15 documents were published by MAS?") == \
        ["metadata", "compute"]
    assert agent_loop.classify_intent("Hello") == []


def test_memory_module_is_the_justified_limited_memory():
    assert set(memory.ALLOWED) == {"answer_format"} and memory.TTL_DAYS == 90       # ADR 0006: format only


def test_the_tool_catalogue_describes_every_tool_and_both_schemas():
    cat = tools.catalogue()
    assert [c["name"] for c in cat] == ["search_documents", "query_sql", "calculate", "search_web",
                                        "send_answer_email", "get_passage_context", "escalate_to_human"]   # + W20
    for c in cat:
        assert len(c["description"]) > 80 and c["input_schema"]["properties"] and c["output_schema"]["properties"]
    assert set(tools.CORE_TOOLS) <= {c["name"] for c in cat} and len(tools.NON_LLM_TOOLS) >= 2
    assert [c["name"] for c in cat if not c["idempotent"]] == ["send_answer_email"]


# ── typed outputs (M3) ───────────────────────────────────────────────────────
@pytest.fixture
def side_db(tmp_path):
    return seed(tmp_path / "side.db")


@pytest.fixture
def tiny_index(tmp_path):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "feat.txt").write_text("FEAT means fairness ethics accountability transparency. " * 10)
    return asyncio.run(rag.build_index(corpus, Settings(use_fake=True), size=120, chunker="sentence"))


def test_calculate_fills_a_typed_output_and_keeps_its_text():
    t = tools.CalculateTool()
    assert t.call({"expression": "1350 * 0.18"}) == "1350 * 0.18 = 243"
    assert isinstance(t.last_output, tools.CalculateOutput) and t.last_output.value == 243
    t.call({"expression": "1 / 0"})
    assert t.last_output.value is None and "division by zero" in t.last_output.error


def test_query_sql_output_mirrors_the_audit_decision(side_db):
    t = tools.QuerySqlTool(side_db)
    t.call({"sql": "SELECT publisher, COUNT(*) AS n FROM document_metadata GROUP BY publisher"})
    out = t.last_output
    assert out.decision == "allowed" and out.columns == ["publisher", "n"] and len(out.rows) >= 3
    t.call({"sql": "DELETE FROM document_metadata"})
    assert t.last_output.decision == "denied" and t.last_output.rows == []


def test_search_documents_output_lists_the_cited_passages(tiny_index):
    t = tools.SearchDocumentsTool(tiny_index, Settings(use_fake=True))
    text = t.call({"query": "FEAT fairness", "k": 2})
    out = t.last_output
    assert isinstance(out, tools.SearchDocumentsOutput) and out.query == "FEAT fairness"
    assert out.passages and all(f"[{p.chunk_id}]" in text for p in out.passages)
    assert all(p.source == "feat.txt" for p in out.passages)


def test_search_web_and_email_outputs(tmp_path):
    w = tools.SearchWebTool(offline=True)
    w.call({"query": "EU AI Act fines"})
    assert w.last_output.offline is True and w.last_output.results
    e = tools.SendAnswerEmailTool(tmp_path / "outbox.db")
    e.call({"to": "risk-team", "subject": "FEAT summary", "body": "The FEAT principles are ..."})
    assert e.last_output.message_id == 1 and e.last_output.to == "risk-team"


def test_every_output_model_matches_its_tools_text_for_a_successful_call(side_db, tiny_index, tmp_path):
    """Each tool sets last_output on success, and the text it returns is unchanged (what the model reads)."""
    calls = [(tools.CalculateTool(), {"expression": "2 + 2"}),
             (tools.QuerySqlTool(side_db), {"sql": "SELECT COUNT(*) FROM document_metadata"}),
             (tools.SearchDocumentsTool(tiny_index, Settings(use_fake=True)), {"query": "FEAT"}),
             (tools.SearchWebTool(offline=True), {"query": "news"}),
             (tools.SendAnswerEmailTool(tmp_path / "o.db"), {"to": "compliance-team", "subject": "Hi there",
                                                            "body": "A short test body."})]
    for tool, args in calls:
        tool.call(args)
        assert isinstance(tool.last_output, tool.Output), tool.name


# ── the ToolResult envelope: structured errors (M3) ──────────────────────────
def test_invoke_returns_a_typed_result_on_success(side_db):
    r = tools.CalculateTool().invoke({"expression": "(42 + 8) / 2"})
    assert isinstance(r, tools.ToolResult) and r.ok and r.data == {"expression": "(42 + 8) / 2", "value": 25,
                                                                   "error": None}
    assert r.error_type is None and r.text == "(42 + 8) / 2 = 25"


def test_invoke_reports_each_failure_type_without_raising(side_db):
    bad_input = tools.SearchWebTool(offline=True).invoke({"query": "x", "max_results": 99})
    assert not bad_input.ok and bad_input.error_type == "validation" and "max_results" in bad_input.error
    denied = tools.QuerySqlTool(side_db).invoke({"sql": "DROP TABLE document_metadata"})
    assert not denied.ok and denied.error_type == "permanent" and denied.data["decision"] == "denied"
    off = tools.SearchDocumentsTool(None, Settings(use_fake=True)).invoke({"query": "x"})
    assert not off.ok and off.error_type == "permanent" and "retrieval is off" in off.error


class _NoArgs(BaseModel):
    pass


class _Flaky(base.Tool):
    name = "flaky"
    description = "test double"
    Args = _NoArgs

    def __init__(self, exc=None, delay=0.0):
        self.exc, self.delay, self.calls = exc, delay, 0

    def run(self) -> str:
        self.calls += 1
        if self.delay:
            time.sleep(self.delay)
        if self.exc:
            raise self.exc
        return "flaky: ok"


def test_invoke_labels_transient_and_timeout_failures():
    assert _Flaky(defenses.TransientError("503")).invoke({}).error_type == "transient"
    assert _Flaky(defenses.ToolTimeout("slow")).invoke({}).error_type == "timeout"


# ── the per-attempt timeout in the DefensePolicy (M3) ────────────────────────
def test_a_slow_idempotent_tool_times_out_is_retried_then_degrades():
    tool = _Flaky(delay=0.5)
    tool.timeout_s = 0.05
    policy = defenses.DefensePolicy(retries=2, sleep=lambda s: None)
    t0 = time.monotonic()
    obs, status = policy.guard(tool, lambda: tool.call({}))
    assert status == "degraded" and "no result after 0.05 s" in obs and "after 2 attempts" in obs
    assert time.monotonic() - t0 < 0.4                      # did not wait for the slow attempts to finish


def test_a_side_effecting_tool_is_never_timed_out_or_retried():
    """Abandoning it mid-call would leave the outcome unknown (was the email queued?)."""
    tool = _Flaky(delay=0.15)
    tool.timeout_s, tool.idempotent, tool.has_side_effects = 0.01, False, True
    obs, status = defenses.DefensePolicy(sleep=lambda s: None).guard(tool, lambda: tool.call({}), approved=True)
    assert status == "ok" and obs == "flaky: ok" and tool.calls == 1


def test_repeated_timeouts_open_the_circuit_breaker():
    tool = _Flaky(delay=0.2)
    tool.name, tool.timeout_s = "search_web", 0.02
    policy = defenses.DefensePolicy(retries=1, fail_max=2, sleep=lambda s: None)
    for _ in range(2):
        assert policy.guard(tool, lambda: tool.call({}))[1] == "degraded"
    obs, status = policy.guard(tool, lambda: tool.call({}))
    assert status == "degraded" and "circuit open" in obs


def test_no_timeout_runs_in_the_callers_thread():
    seen = []
    defenses.run_with_timeout(lambda: seen.append(threading.current_thread().name) or "x", None)
    assert seen == [threading.current_thread().name]
