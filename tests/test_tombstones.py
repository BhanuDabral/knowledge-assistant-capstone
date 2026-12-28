"""tests/test_tombstones.py — W10 KB lifecycle on an in-memory Qdrant: tombstones, the live filter,
the update flow and its cache invalidation. Offline (fake embedder, no PII scrub)."""
import asyncio
import os
import uuid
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


# M3 (ADR 0001 §19): PIPELINE_LIFECYCLE_CLOUD=1 runs every test here against the Qdrant server in .env instead of
# an in-memory client, each on its own throwaway collection (lifecycle_test_<random>) that is deleted afterwards.
# Never the live collection. Run it through scripts/cloud_lifecycle_check.py, which also checks the live collection
# is untouched. Offline by default.
CLOUD = os.environ.get("PIPELINE_LIFECYCLE_CLOUD") == "1"
THROWAWAY_PREFIX = "lifecycle_test_"


def throwaway_name() -> str:
    from src.rag.store import SHIPPED_INDEX
    name = f"{THROWAWAY_PREFIX}{uuid.uuid4().hex[:10]}"
    assert name.startswith(THROWAWAY_PREFIX) and name != SHIPPED_INDEX.split(":", 1)[1]
    return name


@pytest.fixture
def index(corpus, settings):
    from qdrant_client import QdrantClient
    built = asyncio.run(rag.build_index(corpus, settings, size=120, overlap=20))
    if not CLOUD:
        yield qs.upsert_index(built, "kb", client=QdrantClient(location=":memory:"))
        return
    from dotenv import load_dotenv
    load_dotenv()
    if not os.environ.get("QDRANT_URL", "").strip():
        pytest.fail("PIPELINE_LIFECYCLE_CLOUD=1 needs QDRANT_URL in .env")
    client = qs.get_client()
    name = throwaway_name()
    assert not client.collection_exists(name)
    try:
        yield qs.upsert_index(built, name, client=client)
    finally:
        client.delete_collection(name)


def ask_vec(text):
    return rag.fake_embed([text])[0]


# ─── the IsNull trap (W10 Day 2), pinned ────────────────────────────────────

def test_isempty_matches_absent_field_and_isnull_does_not(index):
    from qdrant_client.models import Filter, IsNullCondition, PayloadField
    live = index.client.count(index.collection, count_filter=Filter(must=[qs.live_condition()]), exact=True).count
    is_null = index.client.count(index.collection, count_filter=Filter(must=[IsNullCondition(is_null=PayloadField(
        key="deleted_at"))]), exact=True).count
    assert live == len(index) and is_null == 0          # fresh chunks have NO deleted_at field at all


# ─── tombstones + the live filter ───────────────────────────────────────────

def test_tombstone_marks_only_that_source_and_only_once(index):
    n_leave = index.count("leave.txt")
    assert n_leave > 0
    total = len(index)
    assert qs.tombstone_source(index.client, index.collection, "leave.txt", at=1000.0) == n_leave
    assert index.count("leave.txt") == 0 and index.count("leave.txt", live_only=False) == n_leave
    assert len(index) == total - n_leave and index.count(live_only=False) == total    # len = live chunks
    assert index.count("feat.txt") > 0                  # other documents untouched
    assert qs.tombstone_source(index.client, index.collection, "leave.txt", at=2000.0) == 0   # already dead: not re-stamped
    stamps = {p.payload["deleted_at"] for p in index.client.scroll(index.collection, limit=100)[0] if "deleted_at" in p.payload}
    assert stamps == {1000.0}


def test_search_and_all_chunks_skip_tombstoned_unless_asked(index):
    q = ask_vec("parental leave weeks")
    assert index.search(q, 1)[0]["source"] == "leave.txt"
    qs.tombstone_source(index.client, index.collection, "leave.txt")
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
        qs.upsert_index(built, index.collection, client=index.client)
    qs.upsert_index(built, index.collection, client=index.client, recreate=True)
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
    history = qs.source_history(index.client, index.collection, "leave.txt")
    assert [v["deleted_at"] is None for v in history] == [False, True]          # one old version, one live
    retired, restored = qs.restore_version(index.client, index.collection, "leave.txt", history[0]["deleted_at"])
    assert restored == len(original) and retired == history[1]["chunks"]
    assert sorted(c["text"] for c in index.all_chunks() if c["source"] == "leave.txt") == original
    with pytest.raises(ValueError, match="no chunks"):
        qs.restore_version(index.client, index.collection, "leave.txt", 12345.0)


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


# ─── the failed-update window (DR #2, ADR 0001 §19) ─────────────────────────
# Found by DR #2: the update used to run tombstone → insert, so a failed insert left the document with no live
# chunks and the cache uncleared. These tests were written first, as strict xfails, and confirmed all three gaps
# (0 of 4 chunks live, cache kept, mid-update query found nothing). The flow is now insert → tombstone by id →
# clear cache in a finally. Fault injection: the update flow calls qdrant_store.<fn> at call time, so
# monkeypatching the module attribute reaches it.
NEW_TEXT = "Parental leave is twelve weeks paid and four weeks unpaid. "


def _failing_insert(*args, **kwargs):
    raise RuntimeError("injected: Qdrant upsert failed")


def test_failed_insert_raises_to_the_caller(index, corpus, settings, monkeypatch):
    """Passes today and must keep passing: a failed update is never silent."""
    monkeypatch.setattr(qs, "upsert_chunks", _failing_insert)
    (corpus / "leave.txt").write_text(NEW_TEXT * 6)
    with pytest.raises(RuntimeError, match="injected"):
        asyncio.run(ingest_or_update_source(corpus / "leave.txt", index, settings, scrub=False, doc_meta={}))


def test_failed_insert_leaves_the_old_version_live(index, corpus, settings, monkeypatch):
    original = sorted(c["text"] for c in index.all_chunks() if c["source"] == "leave.txt")
    monkeypatch.setattr(qs, "upsert_chunks", _failing_insert)
    (corpus / "leave.txt").write_text(NEW_TEXT * 6)
    with pytest.raises(RuntimeError):
        asyncio.run(ingest_or_update_source(corpus / "leave.txt", index, settings, scrub=False, doc_meta={}))
    live = sorted(c["text"] for c in index.all_chunks() if c["source"] == "leave.txt")
    assert live == original, f"document has {len(live)} live chunks after a failed update (was {len(original)})"


def test_failed_insert_still_clears_the_cache(index, corpus, settings, monkeypatch):
    q = "How long is parental leave?"
    asyncio.run(rag.rag_answer(q, index, settings))
    assert asyncio.run(rag.rag_answer(q, index, settings)).cache_hit
    monkeypatch.setattr(qs, "upsert_chunks", _failing_insert)
    (corpus / "leave.txt").write_text(NEW_TEXT * 6)
    with pytest.raises(RuntimeError):
        asyncio.run(ingest_or_update_source(corpus / "leave.txt", index, settings, scrub=False, doc_meta={}))
    assert cache.stats(settings.cache_db)["n_entries"] == 0, "cached answers survive a failed update"


def test_concurrent_query_during_an_update_still_finds_the_document(index, corpus, settings, monkeypatch):
    """A query that lands between tombstone and insert (simulated inside the insert call) must not lose the doc."""
    seen = {}
    real_insert = qs.upsert_chunks

    def insert_after_a_concurrent_query(*args, **kwargs):
        seen["sources"] = {h["source"] for h in index.search(ask_vec("parental leave weeks"), 10)}
        return real_insert(*args, **kwargs)

    monkeypatch.setattr(qs, "upsert_chunks", insert_after_a_concurrent_query)
    (corpus / "leave.txt").write_text(NEW_TEXT * 6)
    asyncio.run(ingest_or_update_source(corpus / "leave.txt", index, settings, scrub=False, doc_meta={}))
    assert index.count("leave.txt") > 0                  # the update itself succeeded
    assert "leave.txt" in seen["sources"], "mid-update query found no live chunks of the document"


def test_partial_insert_is_cleaned_up(index, corpus, settings, monkeypatch):
    """A failure after some batches were written deletes those batches: no half version stays live."""
    original = index.count("leave.txt")
    monkeypatch.setattr(qs, "UPSERT_BATCH", 1)
    real_upsert, calls = index.client.upsert, {"n": 0}

    def upsert_fails_on_second_batch(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("injected: batch 2 failed")
        return real_upsert(*args, **kwargs)

    monkeypatch.setattr(index.client, "upsert", upsert_fails_on_second_batch)
    (corpus / "leave.txt").write_text(NEW_TEXT * 60)    # long enough for several chunks, so several batches
    with pytest.raises(RuntimeError, match="batch 2"):
        asyncio.run(ingest_or_update_source(corpus / "leave.txt", index, settings, scrub=False, doc_meta={}))
    assert calls["n"] == 2
    assert index.count("leave.txt") == original and index.count("leave.txt", live_only=False) == original
    assert all("twelve weeks" not in c["text"] for c in index.all_chunks())


def test_failed_tombstone_leaves_both_versions_live_says_so_and_clears_the_cache(index, corpus, settings, monkeypatch):
    q = "How long is parental leave?"
    asyncio.run(rag.rag_answer(q, index, settings))
    original = index.count("leave.txt")

    def tombstone_fails(*args, **kwargs):
        raise RuntimeError("injected: set_payload failed")

    monkeypatch.setattr(qs, "tombstone_points", tombstone_fails)
    (corpus / "leave.txt").write_text(NEW_TEXT * 6)
    with pytest.raises(RuntimeError, match="both are live; re-run the update"):
        asyncio.run(ingest_or_update_source(corpus / "leave.txt", index, settings, scrub=False, doc_meta={}))
    texts = [c["text"] for c in index.all_chunks() if c["source"] == "leave.txt"]
    assert len(texts) > original and any("twelve weeks" in t for t in texts) and any("six weeks" in t for t in texts)
    assert cache.stats(settings.cache_db)["n_entries"] == 0
    monkeypatch.undo()                                   # the re-run the error asks for repairs it
    asyncio.run(ingest_or_update_source(corpus / "leave.txt", index, settings, scrub=False, doc_meta={}))
    assert all("twelve weeks" in c["text"] for c in index.all_chunks() if c["source"] == "leave.txt")


def test_restore_never_leaves_the_document_without_live_chunks(index, corpus, settings, monkeypatch):
    (corpus / "leave.txt").write_text(NEW_TEXT * 6)
    asyncio.run(ingest_or_update_source(corpus / "leave.txt", index, settings, scrub=False, doc_meta={}))
    old = qs.source_history(index.client, index.collection, "leave.txt")[0]["deleted_at"]
    seen = {}
    real_set = index.client.set_payload

    def set_payload_after_a_concurrent_query(*args, **kwargs):
        seen["live"] = index.count("leave.txt")
        return real_set(*args, **kwargs)

    monkeypatch.setattr(index.client, "set_payload", set_payload_after_a_concurrent_query)
    qs.restore_version(index.client, index.collection, "leave.txt", old)
    assert seen["live"] > 0
    assert all("six weeks" in c["text"] for c in index.all_chunks() if c["source"] == "leave.txt")
