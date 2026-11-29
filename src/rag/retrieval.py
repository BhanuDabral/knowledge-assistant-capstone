"""src/rag/retrieval.py — W9 advanced retrieval: BM25, hybrid (RRF) and cross-encoder reranking.

W6–W8 retrieved by dense similarity only. W9 adds two stages (Track A notebooks, Growth Guide):

    question ─┬─ dense:  index.search(embedding)  top-N ─┐
              └─ BM25:   keyword scores           top-N ─┴─ RRF (k = 60) → top-10 ─→ cross-encoder → top-k

Modes (PIPELINE_RETRIEVAL, read by naive_rag.retrieve):
    dense          W8 behaviour, unchanged (the default)
    bm25           keyword search alone (a control)
    hybrid         BM25 + dense fused with Reciprocal Rank Fusion
    dense_rerank   dense top-10 → cross-encoder (a control: the reranker's effect without BM25)
    hybrid_rerank  the full W9 stack

Capstone changes from the Growth Guide's version, and why:
  • BM25 is built over the chunks of the index the app already serves (a W6 NumPy index or a
    Qdrant collection, read once with payloads only), cached on that index object: one source
    of truth, so BM25 and dense can never disagree about which chunks exist.
  • The corpus is 5,230 chunks, not the guide's 100–300: BM25 is still in memory (measured
    load and query times are in docs/kpi/wk9-snapshot.md).
  • Every hit keeps the W6 shape (chunk_id, source, page_start, page_end, text, score) so the
    prompt, API, UI and eval are unchanged, plus the evidence the W9 failure analysis needs:
    dense_rank, bm25_rank, rrf_score, rerank_score.
  • The cross-encoder is optional (requirements-local.txt). A rerank mode without it fails
    loudly at API start-up; it never silently falls back to a weaker mode.

W10: no change needed here for tombstones. Every mode reads chunks through the index: dense via
index.search and BM25 via index.all_chunks, and QdrantIndex applies the live filter
(IsEmptyCondition on deleted_at) in both. The Growth Guide's _live_filter() therefore lives in
src/rag/qdrant_store.py (live_condition / build_filter), one layer below this module.
"""
from __future__ import annotations

import asyncio
import re
import time
from typing import Literal

RetrievalMode = Literal["dense", "bm25", "hybrid", "dense_rerank", "hybrid_rerank"]
MODES: tuple[str, ...] = ("dense", "bm25", "hybrid", "dense_rerank", "hybrid_rerank")
RERANK_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"     # ~80 MB, local CPU (W9 Track A)
RRF_K = 60                   # Cormack et al. 2009; the course default
N_PER_RETRIEVER = 10         # candidates each retriever contributes before fusion
N_CANDIDATES = 10            # fused candidates the reranker sees (Track A: rerank cost is linear in this)

_TOKEN = re.compile(r"[a-z0-9][a-z0-9\-/_]*")


def simple_tokenize(text: str) -> list[str]:
    """W9 Day 1 tokenizer: lowercase; hyphens and slashes stay inside tokens ('FSM-N05', 'AC-1042')."""
    return _TOKEN.findall(text.lower())


def needs_bm25(mode: str) -> bool:
    return mode in ("bm25", "hybrid", "hybrid_rerank")


def needs_reranker(mode: str) -> bool:
    return mode.endswith("_rerank")


# ─── BM25 ────────────────────────────────────────────────────────────────────

class BM25Store:
    """BM25Okapi over a list of chunk dicts; search returns the chunks with their BM25 score."""

    def __init__(self, chunks: list[dict]):
        from rank_bm25 import BM25Okapi
        t0 = time.perf_counter()
        self.chunks = chunks
        self.bm25 = BM25Okapi([simple_tokenize(c["text"]) for c in chunks])
        self.build_seconds = round(time.perf_counter() - t0, 2)

    def search(self, question: str, k: int = N_PER_RETRIEVER) -> list[dict]:
        scores = self.bm25.get_scores(simple_tokenize(question))
        best = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:k]
        return [{**self.chunks[i], "score": round(float(scores[i]), 4)} for i in best if scores[i] > 0]


def bm25_for(index) -> BM25Store:
    """The BM25 store for this index, built on first use and kept on the index object."""
    store = getattr(index, "_bm25", None)
    if store is None:
        chunks = index.all_chunks() if hasattr(index, "all_chunks") else index.chunks
        store = BM25Store(chunks)
        index._bm25 = store
    return store


# ─── Fusion ──────────────────────────────────────────────────────────────────

def rrf_fuse(ranked_lists: list[list[dict]], k: int = RRF_K, top_n: int = N_CANDIDATES) -> list[dict]:
    """Reciprocal Rank Fusion: score(chunk) = Σ 1 / (k + rank) over the lists it appears in.

    Rank-based, so BM25 scores (unbounded) and cosine scores (0–1) never need calibrating.
    """
    scores: dict[str, float] = {}
    first_seen: dict[str, dict] = {}
    for ranked in ranked_lists:
        for rank, hit in enumerate(ranked, start=1):
            cid = hit["chunk_id"]
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
            first_seen.setdefault(cid, hit)
    fused = sorted(scores.items(), key=lambda p: p[1], reverse=True)[:top_n]
    return [{**first_seen[cid], "rrf_score": round(s, 5), "score": round(s, 5)} for cid, s in fused]


# ─── Reranking ───────────────────────────────────────────────────────────────

_reranker = None


def get_reranker():
    """The cross-encoder, loaded once. ImportError if sentence-transformers isn't installed."""
    global _reranker
    if _reranker is None:
        try:
            from sentence_transformers import CrossEncoder
        except ImportError as exc:
            raise ImportError("PIPELINE_RETRIEVAL=*_rerank needs sentence-transformers: "
                              "pip install -r requirements-local.txt") from exc
        _reranker = CrossEncoder(RERANK_MODEL)
    return _reranker


def rerank(question: str, candidates: list[dict], reranker=None) -> list[dict]:
    """Score every (question, chunk text) pair with the cross-encoder; best first. Keeps all candidates."""
    if not candidates:
        return []
    reranker = reranker or get_reranker()
    scores = reranker.predict([(question, c["text"]) for c in candidates])
    scored = [{**c, "rerank_score": round(float(s), 4), "score": round(float(s), 4)}
              for c, s in zip(candidates, scores)]
    return sorted(scored, key=lambda h: h["rerank_score"], reverse=True)


# ─── The ranked list for a mode ──────────────────────────────────────────────

def _with_ranks(hits: list[dict], key: str) -> list[dict]:
    return [{**h, key: r} for r, h in enumerate(hits, start=1)]


def ranked(question: str, query_vec, index, mode: str, timings: dict | None = None) -> list[dict]:
    """The full ranked candidate list for one mode (up to N_CANDIDATES deep), best first.

    query_vec: the question's embedding (unused by "bm25"). timings: filled with ms per stage.
    """
    if mode not in MODES:
        raise ValueError(f"retrieval mode must be one of {MODES}, got {mode!r}")
    t = timings if timings is not None else {}

    def clock(stage, fn):
        t0 = time.perf_counter()
        out = fn()
        t[stage] = round((time.perf_counter() - t0) * 1000, 1)
        return out

    dense = clock("dense_ms", lambda: _with_ranks(index.search(query_vec, N_PER_RETRIEVER), "dense_rank")) \
        if mode != "bm25" else []
    bm25 = clock("bm25_ms", lambda: _with_ranks(bm25_for(index).search(question, N_PER_RETRIEVER), "bm25_rank")) \
        if needs_bm25(mode) else []
    if mode == "dense" or mode == "dense_rerank":
        candidates = dense
    elif mode == "bm25":
        candidates = bm25
    else:
        candidates = clock("rrf_ms", lambda: _merge_ranks(rrf_fuse([dense, bm25]), dense, bm25))
    if needs_reranker(mode):
        candidates = clock("rerank_ms", lambda: rerank(question, candidates[:N_CANDIDATES]))
    return candidates[:N_CANDIDATES]


def _merge_ranks(fused: list[dict], dense: list[dict], bm25: list[dict]) -> list[dict]:
    """Record each fused chunk's rank in BOTH source lists (None where it didn't appear)."""
    d = {h["chunk_id"]: h["dense_rank"] for h in dense}
    b = {h["chunk_id"]: h["bm25_rank"] for h in bm25}
    return [{**h, "dense_rank": d.get(h["chunk_id"]), "bm25_rank": b.get(h["chunk_id"])} for h in fused]


async def ranked_async(question: str, query_vec, index, mode: str, timings: dict | None = None) -> list[dict]:
    """ranked() off the event loop: BM25 and the cross-encoder are CPU-bound."""
    return await asyncio.to_thread(ranked, question, query_vec, index, mode, timings)
