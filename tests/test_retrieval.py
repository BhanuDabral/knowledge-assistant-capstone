"""tests/test_retrieval.py — W9 retrieval modes: BM25, RRF, rerank, dispatch. Offline (fake embeddings,
a fake cross-encoder; Qdrant in-memory mode)."""
import asyncio

import pytest
from pydantic import ValidationError

from src.pipeline.settings import Settings
from src.rag import naive_rag as rag
from src.rag import qdrant_store as qs
from src.rag import retrieval as rv

pytestmark = [pytest.mark.filterwarnings("ignore:Local mode performs exact:UserWarning"),
              pytest.mark.filterwarnings("ignore:Payload indexes have no effect:UserWarning")]


@pytest.fixture
def index(tmp_path):
    (tmp_path / "notice.txt").write_text("Notice FSM-N05 sets technology risk rules for banks. " * 8)
    (tmp_path / "feat.txt").write_text("Fairness ethics accountability transparency principles for AI. " * 8)
    (tmp_path / "pdpa.txt").write_text("The research exception has four conditions under the PDPA. " * 8)
    return asyncio.run(rag.build_index(tmp_path, Settings(use_fake=True), size=120, chunker="sentence"))


class FakeCrossEncoder:
    """Scores a pair by how many query words appear in the text (a stand-in for the real model)."""

    def predict(self, pairs):
        return [float(sum(w in t.lower() for w in q.lower().split())) for q, t in pairs]


def test_tokenizer_keeps_ids_whole():
    assert rv.simple_tokenize("Notice FSM-N05, see /v2/alerts and AC-1042.") == \
        ["notice", "fsm-n05", "see", "v2/alerts", "and", "ac-1042"]


def test_rrf_math_matches_the_notebook():
    a = [{"chunk_id": x} for x in ("A", "B", "C")]
    b = [{"chunk_id": x} for x in ("C", "A", "D")]
    fused = rv.rrf_fuse([a, b], k=60, top_n=4)
    assert [h["chunk_id"] for h in fused] == ["A", "C", "B", "D"]
    assert fused[0]["rrf_score"] == round(1 / 61 + 1 / 62, 5)


def test_bm25_finds_exact_identifier(index):
    hits = rv.bm25_for(index).search("FSM-N05", 3)
    assert hits and all(h["source"] == "notice.txt" for h in hits)
    assert rv.bm25_for(index) is rv.bm25_for(index)            # built once, cached on the index


def test_bm25_drops_zero_score_chunks(index):
    assert rv.bm25_for(index).search("zebra quokka", 5) == []


def test_rerank_orders_by_cross_encoder_and_keeps_all():
    cands = [{"chunk_id": "x", "text": "nothing here"}, {"chunk_id": "y", "text": "four conditions research"}]
    out = rv.rerank("research conditions", cands, reranker=FakeCrossEncoder())
    assert [h["chunk_id"] for h in out] == ["y", "x"] and out[0]["score"] == out[0]["rerank_score"] == 2.0


@pytest.mark.parametrize("mode", rv.MODES)
def test_every_mode_returns_w6_hit_shape(index, mode, monkeypatch):
    monkeypatch.setattr(rv, "_reranker", FakeCrossEncoder())
    vec = rag.fake_embed(["research exception conditions PDPA"])[0]
    timings = {}
    hits = rv.ranked("research exception conditions PDPA", vec, index, mode, timings)
    assert hits and len(hits) <= rv.N_CANDIDATES
    assert {"chunk_id", "source", "page_start", "page_end", "text", "score"} <= hits[0].keys()
    if rv.needs_reranker(mode):
        assert "rerank_ms" in timings and "rerank_score" in hits[0]
    if mode in ("hybrid", "hybrid_rerank"):
        assert "rrf_score" in hits[0] and "dense_rank" in hits[0] and "bm25_rank" in hits[0]


def test_unknown_mode_rejected(index):
    with pytest.raises(ValueError):
        rv.ranked("q", None, index, "colbert")


def test_settings_validate_the_mode(monkeypatch):
    monkeypatch.setenv("PIPELINE_RETRIEVAL", "hybrid_rerank")
    assert Settings(use_fake=True).retrieval_mode == "hybrid_rerank"
    monkeypatch.setenv("PIPELINE_RETRIEVAL", "hybird")
    with pytest.raises(ValidationError):
        Settings(use_fake=True)
    monkeypatch.delenv("PIPELINE_RETRIEVAL")
    assert Settings(use_fake=True).retrieval_mode == "dense"


def test_retrieve_dispatch_dense_is_unchanged(index):
    s = Settings(use_fake=True, retrieval_mode="dense")
    hits, _ = asyncio.run(rag.retrieve("FEAT fairness", index, s, k=2))
    vec = rag.fake_embed(["FEAT fairness"])[0]
    assert [h["chunk_id"] for h in hits] == [h["chunk_id"] for h in index.search(vec, 2)]


def test_retrieve_dispatch_hybrid_rerank_and_bm25(index, monkeypatch):
    monkeypatch.setattr(rv, "_reranker", FakeCrossEncoder())
    hits, _ = asyncio.run(rag.retrieve("FSM-N05 technology risk", index,
                                       Settings(use_fake=True, retrieval_mode="hybrid_rerank"), k=3))
    assert len(hits) == 3 and hits[0]["source"] == "notice.txt" and "rerank_score" in hits[0]
    hits, cost = asyncio.run(rag.retrieve("FSM-N05", index, Settings(use_fake=True, retrieval_mode="bm25"), k=2))
    assert cost == 0.0 and hits[0]["source"] == "notice.txt"


def test_reranker_missing_fails_loudly(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *a, **kw):
        if name == "sentence_transformers":
            raise ImportError("no module")
        return real_import(name, *a, **kw)

    monkeypatch.setattr(rv, "_reranker", None)
    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(ImportError, match="requirements-local.txt"):
        rv.get_reranker()


def test_qdrant_all_chunks_feeds_bm25(index):
    q = qs.upsert_index(index, "w9", qs.get_client(":memory:"))
    chunks = q.all_chunks()
    assert [c["chunk_id"] for c in chunks] == [c["chunk_id"] for c in index.chunks]
    assert rv.bm25_for(q).search("FSM-N05", 1)[0]["source"] == "notice.txt"
