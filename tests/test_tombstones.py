"""tests/test_tombstones.py — W10 KB lifecycle on an in-memory Qdrant: tombstones, the live filter,
the update flow and its cache invalidation. Offline (fake embedder, no PII scrub)."""
import asyncio
import warnings

import numpy as np
import pytest

from src.ingest.pipeline import KB_VERSION, ingest_or_update_source, remove_source
from src.pipeline.settings import Settings
from src.rag import cache
from src.rag import naive_rag as rag
from src.rag import qdrant_store as qs

warnings.filterwarnings("ignore", message="Payload indexes have no effect")


@pytest.fixture
def corpus(tmp_path):
    d = tmp_path / "corpus"
    d.mkdir()
    (d / "leave.txt").write_text("Parental leave is six weeks paid and six weeks unpaid. " * 6)
    (d / "feat.txt").write_text("FEAT means fairness ethics accountability transparency. " * 6)
    return d


@pytest.fixture
def settings(tmp_path):
    return Settings(use_fake=True, cache_enabled=True, cache_db=tmp_path / "cache.db")


@pytest.fixture
def index(corpus, settings):
    from qdrant_client import QdrantClient
    built = asyncio.run(rag.build_index(corpus, settings, size=120, overlap=20))
    return qs.upsert_index(built, "kb", client=QdrantClient(location=":memory:"))


def ask_vec(text):
    return rag.fake_embed([text])[0]


# ─── the IsNull trap (W10 Day 2), pinned ────────────────────────────────────

def test_isempty_matches_absent_field_and_isnull_does_not(index):
    from qdrant_client.models import Filter, IsNullCondition, PayloadField
    live = index.client.count("kb", count_filter=Filter(must=[qs.live_condition()]), exact=True).count
    is_null = index.client.count("kb", count_filter=Filter(must=[IsNullCondition(is_null=PayloadField(
        key="deleted_at"))]), exact=True).count
    assert live == len(index) and is_null == 0          # fresh chunks have NO deleted_at field at all


# ─── tombstones + the live filter ───────────────────────────────────────────

def test_tombstone_marks_only_that_source_and_only_once(index):
    n_leave = index.count("leave.txt")
    assert n_leave > 0
    total = len(index)
    assert qs.tombstone_source(index.client, "kb", "leave.txt", at=1000.0) == n_leave
    assert index.count("leave.txt") == 0 and index.count("leave.txt", live_only=False) == n_leave
    assert len(index) == total - n_leave and index.count(live_only=False) == total    # len = live chunks
    assert index.count("feat.txt") > 0                  # other documents untouched
    assert qs.tombstone_source(index.client, "kb", "leave.txt", at=2000.0) == 0   # already dead: not re-stamped
    stamps = {p.payload["deleted_at"] for p in index.client.scroll("kb", limit=100)[0] if "deleted_at" in p.payload}
    assert stamps == {1000.0}


def test_search_and_all_chunks_skip_tombstoned_unless_asked(index):
    q = ask_vec("parental leave weeks")
    assert index.search(q, 1)[0]["source"] == "leave.txt"
    qs.tombstone_source(index.client, "kb", "leave.txt")
    assert all(h["source"] != "leave.txt" for h in index.search(q, 10))
    assert any(h["source"] == "leave.txt" for h in index.search(q, 10, include_deleted=True))   # audit hatch
    assert {c["source"] for c in index.all_chunks()} == {"feat.txt"}
    assert {c["source"] for c in index.all_chunks(include_deleted=True)} == {"feat.txt", "leave.txt"}


# ─── the update flow ─────────────────────────────────────────────────────────

def test_update_replaces_live_chunks_and_clears_the_cache(index, corpus, settings):
    q = "How long is parental leave?"
    cold = asyncio.run(rag.rag_answer(q, index, settings))
    assert not cold.cache_hit and asyncio.run(rag.rag_answer(q, index, settings)).cache_hit
    n_old = index.count("leave.txt")

    (corpus / "leave.txt").write_text("Parental leave is twelve weeks paid and four weeks unpaid. " * 6)
    result = asyncio.run(ingest_or_update_source(corpus / "leave.txt", index, settings, scrub=False, doc_meta={}))

    assert result["tombstoned"] == n_old and result["ingested"] > 0 and result["cache_cleared"] == 1
    assert result["kb_version"] == KB_VERSION
    live = [c for c in index.all_chunks() if c["source"] == "leave.txt"]
    assert len(live) == result["ingested"] and all("twelve weeks" in c["text"] for c in live)
    assert all("deleted_at" not in c and c["kb_version"] == KB_VERSION for c in live)
    assert not asyncio.run(rag.rag_answer(q, index, settings)).cache_hit       # no stale answer served

    again = asyncio.run(ingest_or_update_source(corpus / "leave.txt", index, settings, scrub=False, doc_meta={}))
    assert again["tombstoned"] == result["ingested"]    # only the then-live chunks, not the old dead ones
    assert index.count("leave.txt", live_only=False) == n_old + 2 * result["ingested"]


def test_keep_cache_leaves_stale_entries_the_incident_scenario(index, corpus, settings):
    q = "How long is parental leave?"
    asyncio.run(rag.rag_answer(q, index, settings))
    (corpus / "leave.txt").write_text("Parental leave is twelve weeks paid and four weeks unpaid. " * 6)
    out = asyncio.run(ingest_or_update_source(corpus / "leave.txt", index, settings, scrub=False, doc_meta={},
                                              clear_cache_after=False))
    assert out["cache_cleared"] == 0
    assert asyncio.run(rag.rag_answer(q, index, settings)).cache_hit             # the stale hit: why clear is default


def test_new_document_and_removal(index, corpus, settings):
    (corpus / "new.txt").write_text("The new circular covers model inventories. " * 6)
    added = asyncio.run(ingest_or_update_source(corpus / "new.txt", index, settings, scrub=False, doc_meta={}))
    assert added["tombstoned"] == 0 and index.count("new.txt") == added["ingested"]
    gone = remove_source("new.txt", index, settings)
    assert gone["tombstoned"] == added["ingested"] and index.count("new.txt") == 0


def test_update_refuses_excluded_or_missing_files(index, settings, tmp_path):
    with pytest.raises(ValueError, match="excluded"):
        (tmp_path / "SAFR.pdf").write_bytes(b"x")
        asyncio.run(ingest_or_update_source(tmp_path / "SAFR.pdf", index, settings, scrub=False, doc_meta={}))
    with pytest.raises(FileNotFoundError):
        asyncio.run(ingest_or_update_source(tmp_path / "nope.txt", index, settings, scrub=False, doc_meta={}))


def test_bulk_upsert_refuses_a_collection_with_updates(index, corpus, settings):
    built = asyncio.run(rag.build_index(corpus, settings, size=120, overlap=20))
    asyncio.run(ingest_or_update_source(corpus / "leave.txt", index, settings, scrub=False, doc_meta={}))
    with pytest.raises(ValueError, match="recreate=True"):
        qs.upsert_index(built, "kb", client=index.client)
    qs.upsert_index(built, "kb", client=index.client, recreate=True)
    assert index.count(live_only=False) == len(built)


def test_mixed_int_and_uuid_ids_keep_a_stable_order(index, corpus, settings):
    asyncio.run(ingest_or_update_source(corpus / "leave.txt", index, settings, scrub=False, doc_meta={}))
    first, second = index.all_chunks(), index.all_chunks()
    assert [c["chunk_id"] for c in first] == [c["chunk_id"] for c in second]
    assert np.all([isinstance(c["text"], str) for c in first])


def test_history_and_restore_roll_an_update_back(index, corpus, settings):
    original = sorted(c["text"] for c in index.all_chunks() if c["source"] == "leave.txt")
    (corpus / "leave.txt").write_text("Parental leave is twelve weeks paid and four weeks unpaid. " * 6)
    asyncio.run(ingest_or_update_source(corpus / "leave.txt", index, settings, scrub=False, doc_meta={}))
    history = qs.source_history(index.client, "kb", "leave.txt")
    assert [v["deleted_at"] is None for v in history] == [False, True]          # one old version, one live
    retired, restored = qs.restore_version(index.client, "kb", "leave.txt", history[0]["deleted_at"])
    assert restored == len(original) and retired == history[1]["chunks"]
    assert sorted(c["text"] for c in index.all_chunks() if c["source"] == "leave.txt") == original
    with pytest.raises(ValueError, match="no chunks"):
        qs.restore_version(index.client, "kb", "leave.txt", 12345.0)


def test_changelog_row(tmp_path):
    from scripts.update_document import log_change
    path = tmp_path / "kb-changelog.md"
    log_change("kb", {"source": "leave.txt", "tombstoned": 4, "ingested": 5, "cache_cleared": 2,
                      "kb_version": KB_VERSION}, "replace", path)
    log_change("kb", {"source": "leave.txt", "tombstoned": 5, "ingested": 5, "cache_cleared": 0,
                      "cache_cleared_flag": False}, "replace", path)
    rows = path.read_text().splitlines()
    assert rows[0] == "# KB changelog" and "| kb | leave.txt | replace | 4 | 5 | 2 | 2026-Q4 |" in rows[-2]
    assert "NO (--keep-cache)" in rows[-1]
