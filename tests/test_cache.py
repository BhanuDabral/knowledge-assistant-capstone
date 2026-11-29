"""tests/test_cache.py — W10 semantic cache: the SQLite store, rag_answer cache-first, the API. Offline."""
import asyncio

import numpy as np
import pytest

from src.pipeline.settings import Settings
from src.rag import cache
from src.rag import naive_rag as rag


def vec(*xs):
    return np.array(xs, dtype=np.float32)


@pytest.fixture
def db(tmp_path):
    return tmp_path / "cache.db"


# ─── the store ───────────────────────────────────────────────────────────────

def test_lookup_on_empty_cache_misses(db):
    assert cache.lookup(vec(1, 0, 0), db_path=db) is None
    assert cache.stats(db)["n_entries"] == 0


def test_put_then_lookup_round_trip_counts_the_hit(db):
    cache.put("What is FEAT?", vec(1, 0, 0), "Fairness, Ethics, Accountability, Transparency", db,
              hits=[{"chunk_id": "feat:p5:c1", "source": "FEAT.pdf", "page_start": 5, "page_end": 5,
                     "score": 0.8, "text": "not stored"}])
    hit = cache.lookup(vec(2, 0, 0), db_path=db)                      # same direction, other length
    assert hit["answer"].startswith("Fairness") and hit["similarity"] == 1.0
    assert hit["matched_question"] == "What is FEAT?"
    assert hit["hits"] == [{"chunk_id": "feat:p5:c1", "source": "FEAT.pdf", "page_start": 5, "page_end": 5,
                            "score": 0.8}]                            # passages kept, their text is not
    assert cache.stats(db)["total_hits"] == 1


def test_threshold_decides_hit_or_miss_and_peek_does_not_count(db):
    cache.put("q", vec(1, 0, 0), "a", db)
    near = vec(0.96, 0.28, 0)                                         # cosine 0.96
    assert cache.lookup(near, threshold=0.95, db_path=db)["similarity"] == pytest.approx(0.96, abs=1e-3)
    assert cache.lookup(near, threshold=0.97, db_path=db) is None
    peek = cache.lookup(vec(0, 1, 0), threshold=-1, db_path=db, record=False)
    assert peek["similarity"] == pytest.approx(0.0, abs=1e-6)         # the best, even far away
    assert cache.stats(db)["total_hits"] == 1                         # only the 0.95 lookup counted


def test_kinds_are_separate_and_put_replaces_the_same_question(db):
    cache.put("Q", vec(1, 0), "structured", db, kind="answer")
    cache.put("q ", vec(1, 0), "structured v2", db, kind="answer")     # same normalised question: replaced
    assert cache.lookup(vec(1, 0), db_path=db, kind="stream") is None
    cache.put("q", vec(1, 0), "streamed", db, kind="stream")
    assert cache.lookup(vec(1, 0), db_path=db, kind="answer")["answer"] == "structured v2"
    assert cache.lookup(vec(1, 0), db_path=db, kind="stream")["answer"] == "streamed"
    assert cache.stats(db)["by_kind"] == {"answer": 1, "stream": 1}
    with pytest.raises(ValueError):
        cache.put("q", vec(1, 0), "x", db, kind="other")


def test_specifics_are_the_digit_bearing_identifiers():
    assert cache.specifics("What does MAS Notice FSM-N05 require?") == {"fsm-n05"}
    assert cache.specifics("Fines in 2026 under Part 9B, Document 3C.") == {"2026", "9b", "3c"}
    assert cache.specifics("What are the FEAT principles?") == frozenset()


def test_identifier_guard_blocks_a_lookalike_and_allows_a_paraphrase(db):
    cache.put("What does MAS Notice FSM-N05 require?", vec(1, 0), "N05 answer", db)
    same_vec = vec(1, 0)                                              # as if the embedder could not tell them apart
    assert cache.lookup(same_vec, db_path=db, question="What does MAS Notice FSM-N06 require?") is None
    assert cache.lookup(same_vec, db_path=db, question="what is required by mas notice fsm-n05")["answer"] == "N05 answer"
    assert cache.lookup(same_vec, db_path=db)["answer"] == "N05 answer"     # guard off: the false hit
    cache.put("What does MAS Notice FSM-N06 require?", vec(0.9, 0.1), "N06 answer", db)
    got = cache.lookup(same_vec, threshold=0.9, db_path=db, question="What does MAS Notice FSM-N06 require?")
    assert got["answer"] == "N06 answer"                              # the eligible entry, though not the closest


def test_vectors_of_another_dimension_are_ignored(db):
    cache.put("fake-embedder question", vec(1, 0, 0), "a", db)
    assert cache.lookup(vec(1, 0, 0, 0), threshold=-1, db_path=db) is None


def test_clear_empties_the_cache_and_keeps_the_table(db):
    cache.put("a", vec(1, 0), "x", db)
    cache.put("b", vec(0, 1), "y", db)
    assert cache.clear(db) == 2
    assert cache.lookup(vec(1, 0), threshold=-1, db_path=db) is None
    assert cache.clear(db) == 0
    cache.put("c", vec(1, 0), "z", db)                                # still usable
    assert [e["question"] for e in cache.entries(db)] == ["c"]


def test_entries_filter_by_question_text(db):
    cache.put("parental leave policy?", vec(1, 0), "x", db)
    cache.put("FEAT principles?", vec(0, 1), "y", db)
    assert [e["question"] for e in cache.entries(db, like="leave")] == ["parental leave policy?"]


# ─── rag_answer: cache-first ─────────────────────────────────────────────────

@pytest.fixture
def index(tmp_path):
    (tmp_path / "corpus").mkdir()
    (tmp_path / "corpus" / "feat.txt").write_text("FEAT means fairness ethics accountability transparency. " * 10)
    (tmp_path / "corpus" / "pdpa.txt").write_text("The PDPA research exception has four conditions. " * 10)
    return asyncio.run(rag.build_index(tmp_path / "corpus", Settings(use_fake=True), size=120, overlap=20))


@pytest.fixture
def cached_settings(db):
    return Settings(use_fake=True, cache_enabled=True, cache_db=db)


async def test_rag_answer_misses_then_hits(index, cached_settings):
    q = "What does FEAT mean?"
    cold = await rag.rag_answer(q, index, cached_settings)
    warm = await rag.rag_answer(q, index, cached_settings)
    assert not cold.cache_hit and warm.cache_hit and warm.cache_similarity == 1.0
    assert warm.answer.content == cold.answer.content
    assert [h["chunk_id"] for h in warm.hits] == [h["chunk_id"] for h in cold.hits]
    assert warm.answer.retries == 0


async def test_distinct_question_misses_and_use_cache_false_bypasses(index, cached_settings):
    await rag.rag_answer("What does FEAT mean?", index, cached_settings)
    other = await rag.rag_answer("How many conditions has the PDPA research exception?", index, cached_settings)
    assert not other.cache_hit
    bypass = await rag.rag_answer("What does FEAT mean?", index, cached_settings, use_cache=False)
    assert not bypass.cache_hit


async def test_cache_off_by_setting_stores_nothing(index, db):
    await rag.rag_answer("What does FEAT mean?", index, Settings(use_fake=True, cache_enabled=False, cache_db=db))
    assert cache.stats(db)["n_entries"] == 0


async def test_stream_answer_is_cached_under_its_own_kind(index, cached_settings):
    q = "What does FEAT mean?"
    await rag.rag_answer(q, index, cached_settings)                   # an "answer" entry only
    first = await rag.rag_stream_answer(q, index, cached_settings)
    second = await rag.rag_stream_answer(q, index, cached_settings)
    assert not first.cache_hit and second.cache_hit
    assert second.answer.content == first.answer.content


def test_threshold_setting_is_validated():
    with pytest.raises(ValueError):
        Settings(use_fake=True, cache_threshold=1.5)


# ─── the API ─────────────────────────────────────────────────────────────────

@pytest.fixture
def cached_client(index, db, monkeypatch):
    import api.main
    from fastapi.testclient import TestClient
    monkeypatch.setattr(api.main, "_index", index)
    monkeypatch.setattr(api.main._settings, "cache_enabled", True)
    monkeypatch.setattr(api.main._settings, "cache_db", db)
    return TestClient(api.main.app)


def test_ask_stream_second_call_is_served_from_cache(cached_client, db):
    q = {"question": "What does FEAT mean?"}
    first = cached_client.post("/ask", json=q).text
    second = cached_client.post("/ask", json=q).text
    assert "Retrieved passages:" in first and "semantic cache" not in first
    assert "Served from the semantic cache (similarity 1.000" in second
    assert first.split("\n\n---")[0].strip() == second.split("\n\n---")[0].strip()
    assert cache.stats(db)["by_kind"] == {"stream": 1}


def test_ask_batched_is_cached_and_metrics_report_it(cached_client):
    q = {"question": "What does FEAT mean?"}
    a1 = cached_client.post("/ask_batched", json=q).json()
    a2 = cached_client.post("/ask_batched", json=q).json()
    assert a1["content"] == a2["content"] and a2["cost_usd"] == 0.0   # fake embedder: the hit costs nothing
    m = cached_client.get("/metrics").json()["cache"]
    assert m["n_entries"] == 1 and m["total_hits"] == 1 and m["threshold"] == 0.95 and m["identifier_guard"]


def test_cache_admin_stats_entries_clear(db, capsys, monkeypatch):
    from scripts import cache_admin
    cache.put("What does MAS Notice FSM-N05 require?", vec(1, 0), "x", db)
    assert cache_admin.main(["--db", str(db), "stats"]) == 0
    assert "entries 1 {'answer': 1}" in capsys.readouterr().out
    cache_admin.main(["--db", str(db), "entries", "--like", "FSM-N05"])
    assert "1 entry matching 'FSM-N05'" in capsys.readouterr().out
    cache_admin.main(["--db", str(db), "clear"])
    assert "cleared 1 entries" in capsys.readouterr().out and cache.stats(db)["n_entries"] == 0


def test_remove_one_entry(db):
    cache.put("Q one", vec(1, 0), "a", db)
    cache.put("Q two", vec(0, 1), "b", db)
    assert cache.remove(" q ONE", db_path=db) == 1 and cache.remove("q one", db_path=db) == 0
    assert [e["question"] for e in cache.entries(db)] == ["Q two"]
