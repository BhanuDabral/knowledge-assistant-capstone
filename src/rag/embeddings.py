"""src/rag/embeddings.py — the M2 brief's embeddings module: one import point for embedding + its cost.

  embed_texts(texts, settings, model)   → (unit-norm float32 matrix, cost in USD). Batches of 200.
      text-embedding-3-small   OpenAI, 1,536 dims, $0.02 / 1M tokens: the shipped embedder (ADR 0003)
      text-embedding-3-large   OpenAI, 3,072 dims: measured in W7, no gain for 6.5× the price
      local:minilm             sentence-transformers all-MiniLM-L6-v2 on this machine, 384 dims, $0
      settings.use_fake        fake_embed: hashed bag of words, offline and deterministic (tests)

Fallback strategy. An index can only be searched with the embedder that built it (1,536 vs 384 dims,
and different vector spaces), so the fallback is chosen per INDEX, never mid-query:
  • no API key / offline / private documents → build the index with local:minilm ($0, nothing leaves
    the machine), or fake_embed for tests;
  • at query time the embedder is checked against the index (check_embedder) and a mismatch fails
    loudly instead of silently returning nonsense neighbours.

Cost tracking. embed_texts returns the USD cost of every call (tokens × src/pipeline/cost.py
EMBED_RATES); build_index records it in the index meta, ingest reports it per document, and
rag_answer adds the query embedding to each answer's cost_usd (KPI 6, cost per query).

Tests: tests/test_rag.py, tests/test_cost.py, tests/test_m2_layout.py.
"""
from src.pipeline.cost import EMBED_RATES, compute_embed_cost_usd
from src.rag.naive_rag import (EMBED_BATCH, EMBED_MODEL, EMBED_MODELS, FAKE_DIM, LOCAL_MODELS, embed_local,
                               embed_question, embed_texts, fake_embed)
from src.rag.naive_rag import _check_embedder as check_embedder

__all__ = ["EMBED_MODEL", "EMBED_MODELS", "LOCAL_MODELS", "FAKE_DIM", "EMBED_BATCH", "EMBED_RATES",
           "embed_texts", "embed_question", "embed_local", "fake_embed", "compute_embed_cost_usd",
           "check_embedder"]
