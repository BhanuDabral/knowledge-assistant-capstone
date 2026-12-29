"""W16 — the /agent loop as a LangGraph StateGraph (src/agents/graph.py, ADR 0007).

Three groups, all offline (fake embeddings, ScriptedRouter, temp side-DB, no sleeps):
  1. the two guardrail nodes the lab asks for: pii_check and cost_limit, each with a failing scenario;
  2. the course-graph bugs the W16 probe found (G1–G6), each pinned so the port cannot regress to them;
  3. equivalence: the graph returns what the raw loop returns on the W14 gauntlet and the W15 memory hooks.
"""
from __future__ import annotations

import csv
import json
import re
from datetime import date
from pathlib import Path

import pytest
from pydantic import BaseModel

from scripts import failure_gauntlet as fg
from scripts.seed_db import seed
from src.agents.agent import STEP_LIMIT_HEAD, Agent, default_tools
from src.agents.defenses import DefensePolicy, PermanentError
from src.agents.graph import COST_CAP_USD, STEP_LIMIT_MSG, GraphAgent, scrub_question
from src.agents.memory import MemoryStore, UserState
from src.agents.router import Decision, ScriptedRouter
from src.agents.toolkit import CalculateTool
from src.agents.toolkit.base import Tool
from src.pipeline.settings import Settings

FAKE = Settings(use_fake=True)
NO_SLEEP = lambda _: None  # noqa: E731
JAN15 = lambda: date(2027, 1, 15)  # noqa: E731
ROOT = Path(__file__).resolve().parents[1]


def _presidio_available() -> bool:
    try:
        from src.ingest.pii import get_analyzer
        get_analyzer()
        return True
    except Exception:  # noqa: BLE001
        return False


@pytest.fixture(scope="module")
def index():
    return fg._tiny_index()


@pytest.fixture
def db(tmp_path):
    return seed(tmp_path / "side.db")


class Recorder(ScriptedRouter):
    """A ScriptedRouter that also keeps every question and history it was shown (what the model would see)."""

    def __init__(self, script=None, fn=None):
        super().__init__(script, fn)
        self.seen: list[str] = []

    def route(self, question, tools, history, context=""):
        self.seen.append(question + "\n" + json.dumps(history))
        return super().route(question, tools, history, context)


def graph(tools, router, **kw) -> GraphAgent:
    kw.setdefault("policy", DefensePolicy(sleep=NO_SLEEP))
    kw.setdefault("pii_mode", "regex")
    return GraphAgent(tools, router, **kw)


# ─── 1 · guardrails ─────────────────────────────────────────────────────────
PII_Q = ("My NRIC is S1234567D, email asha.tan@example.com, mobile +65 9123 4567. "
         "What does the PDPA say about collecting NRIC numbers?")
RAW = ("S1234567D", "asha.tan@example.com", "9123 4567")


def test_pii_check_blocks_pii():
    """Failing scenario: a user pastes their NRIC, email and phone. None of it may reach the model."""
    router = Recorder([Decision.call("calculate", expression="1 + 1"), Decision.answer("Collect NRICs only when …")])
    r = graph([CalculateTool()], router).run(PII_Q)
    assert router.calls == 2
    for seen in router.seen:                                    # every model call: question + history
        assert not any(raw in seen for raw in RAW)
        assert "[NRIC]" in seen and "[EMAIL]" in seen and "[PHONE]" in seen
    assert r["pii_redacted"] == ["EMAIL", "NRIC", "PHONE"] and r["pii_detector"] == "regex"
    assert not any(raw in r["question"] for raw in RAW)          # the API echoes the redacted question
    assert "Personal data in your question was removed before any model call: EMAIL, NRIC, PHONE." in r["answer"]


def test_the_course_regex_would_have_let_the_nric_and_sg_phone_through():
    """Red half of the pair above: Notebook 2's PII pattern (G3) misses the Singapore formats ours catches."""
    course = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\b\d{3}[-.]?\d{2}[-.]?\d{4}\b|\b\d{10}\b")
    left = course.sub("[REDACTED]", PII_Q)
    assert "S1234567D" in left and "9123 4567" in left
    text, types, _ = scrub_question(PII_Q, "regex")
    assert "S1234567D" not in text and "9123 4567" not in text and types == ["EMAIL", "NRIC", "PHONE"]


def test_pii_check_leaves_numbers_that_are_not_personal_alone():
    """The course regex's false positives (G3) stay unredacted here: reference/paragraph numbers, years, counts."""
    for q in ("What changed in the 2018 FEAT principles?", "See reference 202405123 in the circular.",
              "Quote paragraph 1234567890 of the guide.", "The corpus has 874 pages and 5230 chunks.",
              "What does section 3.1.2 say about consent?", "Convert 90 minutes to hours."):
        assert scrub_question(q, "regex")[1] == [], q


@pytest.mark.skipif(not _presidio_available(), reason="Presidio not installed (requirements-ingest.txt)")
def test_no_set_question_is_redacted_with_presidio_on():
    """False-positive check on every question set the agent is measured on (KPI 5, golden, memory, cold start).
    Names are in the guard; without the proper-noun rule Presidio redacted 'Convert' (1 of 131)."""
    qs = []
    for p in ("tool_selection_set.jsonl", "golden_set.jsonl", "golden_paraphrases.jsonl",
              "memory_golden_set.jsonl", "memory_golden_set_capstone.jsonl", "cold_start_questions.jsonl"):
        for line in (ROOT / "data" / p).read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                q = d.get("question") or d.get("paraphrase")
                if q:
                    qs.append(q)
    with (ROOT / "data" / "capstone_questions.csv").open(encoding="utf-8") as f:
        qs += [row["text"] for row in csv.DictReader(f) if row.get("text")]
    assert len(qs) == 131
    flagged = [(q, scrub_question(q, "auto")[1]) for q in qs if scrub_question(q, "auto")[1]]
    assert flagged == []
    assert scrub_question(PII_Q, "auto")[2] == "regex+presidio"


@pytest.mark.skipif(not _presidio_available(), reason="Presidio not installed (requirements-ingest.txt)")
def test_names_are_redacted_but_a_capitalised_verb_is_not():
    """PERSON is kept only when every word is a proper noun (spaCy POS): names go, 'Convert' (VERB) stays."""
    for q, name in (("I'm Asha, email asha.tan@example.com. How much is 15% of 200?", "Asha"),
                    ("My colleague John Tan asked about PDPA consent.", "John Tan"),
                    ("Please forward this to Priya Raman.", "Priya Raman")):
        text, types, _ = scrub_question(q, "auto")
        assert name not in text and "PERSON" in types, q
    text, types, _ = scrub_question("Convert 90 minutes to hours.", "auto")
    assert text == "Convert 90 minutes to hours." and types == []
    from src.ingest.pii import get_analyzer, scrub_pii                       # the W8 default is unchanged
    assert scrub_pii("Convert 90 minutes to hours.", analyzer=get_analyzer()).types == ["PERSON"]


def test_cost_limit_routes_to_degradation():
    """Failing scenario: every routing step costs $0.0015 and the model never stops. After the second think the
    run has spent $0.003 ≥ the $0.002 cap, so the graph makes NO third model call and returns a partial answer."""
    expensive = lambda q, t, h: Decision(tool_call=("calculate", {"expression": "6 * 7"}), cost_usd=0.0015)  # noqa: E731
    router = ScriptedRouter(fn=expensive)
    r = graph([CalculateTool()], router).run("What is 6 * 7, checked again and again?")
    assert router.calls == 2 and len(r["steps"]) == 2
    assert r["stop_reason"] == "cost_limit" and r["stopped"] is False and r["cost_cap_usd"] == COST_CAP_USD
    assert "reached the cost limit of $0.0020" in r["answer"] and r["answer"].endswith("(calculate):\n6 * 7 = 42")
    loop = Agent([CalculateTool()], ScriptedRouter(fn=expensive)).run("same")     # the loop has no such gate
    assert loop["stop_reason"] == "max_steps" and loop["cost_usd"] == pytest.approx(0.006)


def test_cost_limit_with_nothing_gathered_says_so():
    router = ScriptedRouter(fn=lambda q, t, h: Decision(tool_call=("nope", {}), cost_usd=0.003))
    r = graph([CalculateTool()], router).run("anything")
    assert router.calls == 1 and r["stop_reason"] == "cost_limit" and "Nothing usable was gathered" in r["answer"]


# ─── 2 · the course graph's bugs, pinned (ADR 0007 §2) ──────────────────────
def test_g1_the_step_limit_ends_with_a_message_not_an_empty_answer():
    r = graph([CalculateTool()], ScriptedRouter(fn=lambda q, t, h: Decision.call("calculate", expression="1+1"))).run("x")
    assert r["stop_reason"] == "max_steps" and r["stopped"] and len(r["steps"]) == 4
    # W21: a graceful stop — the message, then the last usable result (not STEP_LIMIT_MSG on its own) — and the
    # repeat-call check blocks the three identical calls after the first
    assert r["answer"].startswith(STEP_LIMIT_HEAD) and "Partial answer — the last result (calculate):\n1+1 = 2" in r["answer"]
    assert [s["status"] for s in r["steps"]] == ["ok", "blocked", "blocked", "blocked"]
    assert {s["defense"] for s in r["steps"][1:]} == {"repeat_call"}


def test_g2_an_unknown_tool_and_a_missing_argument_degrade_instead_of_crashing(index, db):
    tools = default_tools(index, FAKE, offline_web=True, db_path=db)
    router = ScriptedRouter([Decision.call("send_email", to="x"), Decision.call("query_sql", purpose="count"),
                             Decision.answer("done")])
    r = graph(tools, router).run("q")
    assert [s["status"] for s in r["steps"]] == ["degraded", "degraded"] and r["answer"] == "done"
    assert "unknown tool 'send_email'" in r["steps"][0]["observation"]
    assert "permanent" in r["steps"][1]["observation"]


class _NoArgs(BaseModel):
    pass


class _Counting(Tool):
    name, description, Args = "flaky", "test tool", _NoArgs

    def __init__(self, exc, idempotent=True, side_effects=False):
        self.exc, self.idempotent, self.has_side_effects, self.calls = exc, idempotent, side_effects, 0

    def run(self, **kw):
        self.calls += 1
        raise self.exc


@pytest.mark.parametrize("exc, idempotent, side_effects, calls, status", [
    (TimeoutError("read timed out"), True, False, 3, "degraded"),     # G6: LangGraph's default would NOT retry
    (PermanentError("401 invalid key"), True, False, 1, "degraded"),  # G6: LangGraph's default WOULD retry (3×)
    (TimeoutError("timed out after send"), False, False, 1, "degraded"),  # G4: never re-run a non-idempotent call
    # (side effects need a human: the graph now PAUSES at the approval node, tests/test_hitl.py; the loop blocks)
])
def test_g4_g6_retries_follow_w14_classify_and_idempotency(exc, idempotent, side_effects, calls, status):
    tool = _Counting(exc, idempotent, side_effects)
    r = graph([tool], ScriptedRouter([Decision.call("flaky"), Decision.answer("ok")])).run("q")
    assert tool.calls == calls and r["steps"][0]["status"] == status and r["answer"] == "ok"


def test_g5_the_cost_gate_runs_before_the_final_think_too():
    """The course checked cost only after a tool, so the answer-writing call was never gated."""
    router = ScriptedRouter([Decision(tool_call=("calculate", {"expression": "1+1"}), cost_usd=0.0025),
                             Decision.answer("2")])
    r = graph([CalculateTool()], router).run("q")
    assert router.calls == 1 and r["stop_reason"] == "cost_limit"


# ─── 3 · equivalence with the raw loop ──────────────────────────────────────
def _same(a: dict, b: dict) -> None:
    for k in a:
        if k != "latency_s":
            assert a[k] == b[k], k


@pytest.mark.parametrize("sc", fg.SCENARIOS, ids=lambda s: s.id)
def test_the_graph_matches_the_loop_on_every_gauntlet_scenario(sc):
    w_loop, w_graph = sc.build(), sc.build()
    loop = w_loop.agent.run(w_loop.question, max_steps=w_loop.max_steps)
    a = w_graph.agent
    g = GraphAgent(a.tools, a.router, policy=a.policy, pii_mode="regex")
    r = g.run(w_graph.question, max_steps=w_graph.max_steps)
    _same(loop, r)
    assert sc.survived(r, w_graph)
    assert r["graph_version"] == "langgraph" and r["pii_redacted"] == []


def test_the_graph_matches_the_loop_on_the_memory_hooks(tmp_path):
    def pair(script):
        out = []
        for cls, extra in ((Agent, {}), (GraphAgent, {"pii_mode": "regex"})):
            store = MemoryStore(tmp_path / f"{cls.__name__}-{len(script)}.db")
            s = UserState(user_id="asha")
            s.set("answer_format", "bullets", today=JAN15)
            store.save_state(s)
            router = ScriptedRouter(list(script))
            out.append((cls([CalculateTool()], router, memory=store, today=JAN15, **extra), router, store))
        return out

    (la, lr, _), (ga, gr, _) = pair([Decision.answer("ok")] * 3)
    for uid in ("asha", "someone_else", None):
        _same(la.run("What is 2 + 2?", user_id=uid), ga.run("What is 2 + 2?", user_id=uid))
        assert lr.last_context == gr.last_context
    (la, lr, ls), (ga, gr, gs) = pair([])
    lres, gres = la.run("Remember that my answer format is prose.", user_id="asha"), \
        ga.run("Remember that my answer format is prose.", user_id="asha")
    _same(lres, gres)
    assert gr.calls == 0 and gs.load_state("asha").get("answer_format") == "prose"


def test_the_committed_mermaid_diagram_matches_the_graph():
    md = (ROOT / "docs" / "wk17-agent-graph.md").read_text(encoding="utf-8")
    g = graph([CalculateTool()], ScriptedRouter())
    assert g.mermaid().strip() in md


# ─── the API on the graph runtime ───────────────────────────────────────────
def test_the_agent_endpoint_on_the_graph_runtime_redacts_and_reports(index, db, monkeypatch, caplog):
    import logging

    import api.main
    from fastapi.testclient import TestClient
    from src.agents.graph import build_graph_agent
    monkeypatch.setattr(api.main, "_agent", build_graph_agent(index, FAKE, db_path=db, pii_mode="regex"))
    with caplog.at_level(logging.INFO):
        body = TestClient(api.main.app).post(
            "/agent", json={"question": "I'm asha.tan@example.com. How much is 15% of 200?"}).json()
    assert body["graph_version"] == "langgraph" and body["pii_redacted"] == ["EMAIL"]
    assert body["steps"][0]["status"] == "ok" and body["stop_reason"] == "final"
    assert "asha.tan@example.com" not in caplog.text and "[EMAIL]" in caplog.text     # the log never sees it


def test_the_runtime_setting_rejects_a_typo(monkeypatch):
    from pydantic import ValidationError
    monkeypatch.setenv("PIPELINE_AGENT_RUNTIME", "grpah")
    with pytest.raises(ValidationError):
        Settings()
    monkeypatch.setenv("PIPELINE_AGENT_RUNTIME", "graph")
    assert Settings().agent_runtime == "graph"


def test_build_agent_follows_the_runtime_setting(index, db, monkeypatch):
    from src.agents.agent import build_agent
    monkeypatch.delenv("PIPELINE_AGENT_RUNTIME", raising=False)
    a = build_agent(index, Settings(use_fake=True), db_path=db)                    # default since the switch: graph
    assert type(a) is GraphAgent and a.policy is not None and a.router.name == "stub"
    monkeypatch.setenv("PIPELINE_AGENT_RUNTIME", "loop")                           # the fallback
    assert type(build_agent(index, Settings(use_fake=True), db_path=db)) is Agent
    assert type(build_agent(index, Settings(use_fake=True), db_path=db, runtime="graph")) is GraphAgent
