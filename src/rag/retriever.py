"""src/rag/retriever.py — the M2 brief's retrieval module: dense, BM25, hybrid and re-ranking.

    question ─┬─ dense:  index.search(embedding)  top-10 ─┐
              └─ BM25:   keyword scores           top-10 ─┴─ RRF (k = 60) → top-10 ─→ cross-encoder → top-k

  retrieve(question, index, settings, k)   the entry point the app uses: embeds the question, runs the
                                           mode in settings (PIPELINE_RETRIEVAL), returns top-k hits + cost
  ranked / ranked_async                    one mode over an already-embedded question
  BM25Store, bm25_for                      BM25 over the chunks the index serves (live chunks only)
  rrf_fuse                                 Reciprocal Rank Fusion of several ranked lists
  rerank, get_reranker                     cross-encoder/ms-marco-MiniLM-L-6-v2 (local, optional)

Modes: dense (the shipped default) | bm25 | hybrid | dense_rerank | hybrid_rerank. Top-k is k (default 3).
W9 measured hybrid + rerank against dense: no gain (P@3 15/18 both; MRR 0.680 vs 0.778), so dense stays
the default; W12 measured k = 5: missed its pre-set bar, k = 3 stays. ADR 0003 §8.

Tests: tests/test_retrieval.py, tests/test_m2_layout.py.
"""
from src.rag.naive_rag import retrieve
from src.rag.retrieval import (MODES, N_CANDIDATES, N_PER_RETRIEVER, RERANK_MODEL, RRF_K, BM25Store, bm25_for,
                               get_reranker, needs_bm25, needs_reranker, ranked, ranked_async, rerank,
                               rrf_fuse, simple_tokenize)

RETRIEVAL_MODES = MODES
DEFAULT_MODE = "dense"
DEFAULT_TOP_K = 3

__all__ = ["RETRIEVAL_MODES", "DEFAULT_MODE", "DEFAULT_TOP_K", "RERANK_MODEL", "RRF_K", "N_PER_RETRIEVER",
           "N_CANDIDATES", "retrieve", "ranked", "ranked_async", "BM25Store", "bm25_for", "rrf_fuse", "rerank",
           "get_reranker", "needs_bm25", "needs_reranker", "simple_tokenize"]
