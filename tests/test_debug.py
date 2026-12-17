"""tests/test_debug.py — W12: the offline drill (each scenario breaks exactly one stage) and the live
trace of the real pipeline (offline: fake embedder + fake LLM)."""
import asyncio

import pytest

from scripts import debug_drill
from src.debug.drill_pipeline import load_golden, run_query
from src.debug.scenarios import BUCKETS, SCENARIOS, get, grade


@pytest.fixture(scope="module")
def golden():
    return load_golden()


def trace_of(sid, golden):
    return run_query(golden[get(sid).question_id], sid, golden)


# ─── the drill ───────────────────────────────────────────────────────────────

def test_six_scenarios_four_buckets_every_bucket_used():
    assert [s.id for s in SCENARIOS] == ["S1", "S2", "S3", "S4", "S5", "S6"]
    assert {s.bucket for s in SCENARIOS} == set(BUCKETS)


def test_healthy_trace_is_clean(golden):
    tr = run_query(golden["g001"], "healthy", golden)
    assert [s.stage for s in tr.stages] == ["embed", "cache", "retrieve", "rerank", "prompt", "generate"]
    assert tr.get("retrieve").detail["chunk_ids"][:2] == ["g001-a", "g001-b"]
    assert tr.get("prompt").detail["has_grounding_instruction"] and all(s.ok for s in tr.stages)


def test_each_scenario_shows_its_trace_tell(golden):
    assert "g015-b" not in trace_of("S1", golden).get("retrieve").detail["chunk_ids"]            # recall miss
    assert trace_of("S2", golden).get("retrieve").detail["chunk_ids"][0].startswith("kb-")        # precision noise
    s3 = trace_of("S3", golden)
    assert s3.get("retrieve").detail["chunk_ids"][:2] == ["g001-a", "g001-b"] and "150%" in s3.answer   # generation
    assert trace_of("S4", golden).get("prompt").detail["has_grounding_instruction"] is False       # prompt
    s5 = trace_of("S5", golden)
    assert [s.stage for s in s5.stages] == ["embed", "cache"] and s5.get("cache").detail["cached_for_question"] == "g003"
    s6 = trace_of("S6", golden)
    assert not s6.get("generate").ok and s6.get("generate").latency_ms == 30000                   # infra


def test_grader_reveals_the_key_only_on_a_correct_bucket():
    ok, msg = grade("S5", "infra")
    assert ok and "Stale cache" in msg
    ok, msg = grade("S5", "generation")
    assert not ok and "cache/generate" in msg and "Stale" not in msg
    assert grade("S1", "magic")[0] is False


def test_drill_cli_exit_codes(capsys):
    assert debug_drill.main(["grade", "S4", "prompt"]) == 0
    assert debug_drill.main(["grade", "S4", "retrieval"]) == 1
    assert debug_drill.main(["run", "s2"]) == 0 and "kb-441" in capsys.readouterr().out


# ─── the live trace (offline) ────────────────────────────────────────────────

@pytest.fixture
def index(tmp_path):
    from src.pipeline.settings import Settings
    from src.rag import naive_rag as rag
    (tmp_path / "c").mkdir()
    (tmp_path / "c" / "feat.txt").write_text("FEAT means fairness ethics accountability transparency. " * 10)
    (tmp_path / "c" / "pdpa.txt").write_text("The PDPA research exception has four conditions. " * 10)
    return asyncio.run(rag.build_index(tmp_path / "c", Settings(use_fake=True), size=120, overlap=20))


def test_live_trace_records_every_stage_and_marks_relevant_chunks(index):
    from src.debug.live_trace import trace_query
    from src.pipeline.settings import Settings
    s = Settings(use_fake=True)
    expected = {"sources": [{"doc": "feat.txt", "pages": [1]}]}
    tr = asyncio.run(trace_query("What does FEAT mean?", index, s, 2, expected=expected, ideal_answer="FEAT = ..."))
    assert [st.stage for st in tr.stages] == ["embed", "cache", "retrieve", "rerank", "prompt", "generate"]
    r = tr.get("retrieve")
    assert r.detail["relevant"][0] is True and "page hit@2: YES" in r.summary
    assert tr.get("prompt").detail["has_grounding_instruction"] is True
    assert tr.get("generate").detail["cited_not_retrieved"] == [] and tr.answer


def test_live_trace_cache_hit_short_circuits(index, tmp_path):
    from src.debug.live_trace import trace_query
    from src.pipeline.settings import Settings
    from src.rag import naive_rag as rag
    s = Settings(use_fake=True, cache_enabled=True, cache_db=tmp_path / "cache.db")
    asyncio.run(rag.rag_answer("What does FEAT mean?", index, s))                      # cache it
    tr = asyncio.run(trace_query("What does FEAT mean?", index, s, use_cache=True))
    assert [st.stage for st in tr.stages] == ["embed", "cache"] and tr.get("cache").detail["cache_hit"]


def test_live_trace_shows_a_generation_error_as_infra(index, monkeypatch):
    from src.debug.live_trace import trace_query
    from src.pipeline import llm
    from src.pipeline.settings import Settings

    async def boom(*a, **k):
        raise TimeoutError("timeout after 60000ms")
    monkeypatch.setattr(llm, "ask_llm", boom)
    tr = asyncio.run(trace_query("What does FEAT mean?", index, Settings(use_fake=True)))
    g = tr.get("generate")
    assert not g.ok and "TimeoutError" in g.summary and tr.answer.startswith("(no answer")
