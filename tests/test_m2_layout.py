"""tests/test_m2_layout.py — the Capstone Milestone 2 brief's file names point at the real, tested code.

The brief asks for src/rag/{chunker,embeddings,store,retriever}.py, ask_rag() and scripts/kb_{add,update,delete}.py.
The code was built week by week under other names; these modules gather it. Offline (fake embedder + fake LLM).
"""
import asyncio

import pytest

from src.pipeline.settings import Settings
from src.rag import chunker, embeddings, naive_rag, qdrant_store, retrieval, retriever, store


@pytest.mark.parametrize("module", [chunker, embeddings, store, retriever])
def test_every_exported_name_exists(module):
    missing = [name for name in module.__all__ if not hasattr(module, name)]
    assert not missing


def test_the_modules_re_export_the_shipped_code_not_copies():
    assert chunker.chunk_sentences is naive_rag.chunk_sentences
    assert embeddings.embed_texts is naive_rag.embed_texts
    assert store.QdrantIndex is qdrant_store.QdrantIndex and store.upsert_chunks is qdrant_store.upsert_chunks
    assert retriever.rrf_fuse is retrieval.rrf_fuse and retriever.rerank is retrieval.rerank
    assert retriever.RETRIEVAL_MODES == retrieval.MODES and retriever.DEFAULT_MODE in retrieval.MODES


def test_sentence_chunks_keep_metadata_and_whole_sentences():
    pages = ["First sentence here. Second one follows. " * 8, "Page two starts. And ends here. " * 8]
    chunks = chunker.chunk_document("My Doc.pdf", pages, size=120, overlap=0, chunker="sentence")
    assert chunks and all(len(c["text"]) <= 120 for c in chunks)
    assert all(c["text"].rstrip().endswith(".") for c in chunks)             # never cut mid-sentence
    assert {"chunk_id", "source", "page_start", "page_end"} <= set(chunks[0])
    assert chunks[0]["source"] == "My Doc.pdf" and chunks[-1]["page_end"] == 2


def test_embeddings_fallback_is_offline_and_costs_nothing():
    vecs, cost = asyncio.run(embeddings.embed_texts(["FEAT fairness", "PDPA consent"], Settings(use_fake=True)))
    assert vecs.shape == (2, embeddings.FAKE_DIM) and cost == 0.0
    assert embeddings.compute_embed_cost_usd("text-embedding-3-small", 1_000_000) == pytest.approx(0.02)


@pytest.fixture
def tiny_index(tmp_path):
    (tmp_path / "feat.txt").write_text("FEAT means fairness ethics accountability transparency. " * 10)
    (tmp_path / "pdpa.txt").write_text("The PDPA research exception has four conditions. " * 10)
    return asyncio.run(naive_rag.build_index(tmp_path, Settings(use_fake=True), size=120, chunker="sentence"))


def test_store_filters_by_source(tiny_index):
    vec = embeddings.fake_embed(["PDPA research exception"])[0]
    hits = tiny_index.search(vec, k=3, filters={"source": "feat.txt"})
    assert hits and {h["source"] for h in hits} == {"feat.txt"}


@pytest.mark.asyncio
async def test_retriever_returns_top_k_with_sources(tiny_index):
    hits, _ = await retriever.retrieve("what does FEAT fairness ethics mean", tiny_index, Settings(use_fake=True), k=2)
    assert len(hits) == 2 and hits[0]["source"] == "feat.txt"
    assert {"chunk_id", "page_start", "page_end", "text"} <= set(hits[0])


@pytest.mark.asyncio
async def test_ask_rag_is_rag_answer_with_sources(tiny_index):
    result = await naive_rag.ask_rag("What does FEAT mean?", tiny_index, Settings(use_fake=True), k=2,
                                     use_cache=False)
    assert result.answer.content and len(result.hits) == 2
    assert set(result.answer.sources) <= {h["chunk_id"] for h in result.hits}     # only retrieved ids are cited
    assert result.cache_hit is False


def test_kb_scripts_select_the_right_update_path():
    from scripts import kb_add, kb_delete, kb_update
    from scripts.update_document import parse_args
    assert parse_args(kb_add.build_argv(["new.pdf"])).only == "add"
    assert parse_args(kb_update.build_argv(["old.pdf"])).only == "update"
    args = parse_args(kb_delete.build_argv(["old.pdf"]))
    assert args.remove and args.only is None


def test_add_and_update_refuse_the_wrong_case():
    from scripts.update_document import only_check
    assert "kb_update" in only_check("add", "a.pdf", live=12)
    assert only_check("add", "a.pdf", live=0) is None
    assert "kb_add" in only_check("update", "a.pdf", live=0)
    assert only_check("update", "a.pdf", live=12) is None
    assert only_check(None, "a.pdf", live=0) is None                          # update_document alone: add or replace
