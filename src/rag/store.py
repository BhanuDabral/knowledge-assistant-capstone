"""src/rag/store.py — the M2 brief's vector-store module: one import point for both backends.

Deviation from the brief: the brief names Chroma; the capstone uses Qdrant (W7 decision, ADR 0003 §4–5:
persistence as a service, HNSW, payload filters, free cloud tier, and the course's W8–W10 labs build on it).
Chroma was considered and rejected there. Everything the brief asks of the store is here:

  Document indexing      upsert_index (a whole index), upsert_chunks (one document, all or nothing)
  Metadata filtering     build_filter / source_filter: source, publisher, doc_type, year … (payload
                         indexes), plus live_condition, which hides tombstoned chunks in every search
  Similarity search      QdrantIndex.search(query_vec, k, filters) → top-k chunks with a cosine score
  Source retrieval       every hit carries chunk_id, source, page_start, page_end, text (+ section_path,
                         publisher, year on capstone_chunks_v2), which the answer cites
  KB lifecycle (W10)     live_ids, tombstone_points, tombstone_source, source_history, restore_version

open_index("qdrant:<collection>") opens Qdrant; any other path opens the W6 NumPy RagIndex, kept as the
reference backend (same interface: .meta, len(), .search). The shipped index is qdrant:capstone_chunks_v2.

Tests: tests/test_qdrant_store.py, tests/test_tombstones.py (embedded Qdrant, offline), tests/test_m2_layout.py.
"""
from src.rag.naive_rag import RagIndex, load_index, save_index, top_k
from src.rag.qdrant_store import (DEFAULT_COLLECTION, QDRANT_PREFIX, QdrantIndex, build_filter, get_client,
                                  live_condition, live_ids, matches, open_index, restore_version,
                                  source_filter, source_history, tombstone_points, tombstone_source,
                                  upsert_chunks, upsert_index)

SHIPPED_INDEX = "qdrant:capstone_chunks_v2"

__all__ = ["SHIPPED_INDEX", "DEFAULT_COLLECTION", "QDRANT_PREFIX", "QdrantIndex", "RagIndex", "open_index",
           "get_client", "upsert_index", "upsert_chunks", "build_filter", "source_filter", "live_condition",
           "matches", "live_ids", "tombstone_points", "tombstone_source", "source_history", "restore_version",
           "top_k", "save_index", "load_index"]
