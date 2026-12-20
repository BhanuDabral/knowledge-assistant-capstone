"""src/rag/chunker.py — the M2 brief's chunking module: one import point for every chunker.

The code lives where each week built it; this module gathers it under the brief's file name.

  chunk_sentences   W7 sentence-aware chunks: whole sentences, ≤ size characters (default 500).
                    A sentence longer than size is windowed. No overlap: chunks end on sentence
                    boundaries, so a sentence is never cut in half.            (src/rag/naive_rag.py)
  chunk_text        W6 fixed window, size/overlap characters (500/50). Kept as the reference.
  chunk_document    one document's pages → chunk dicts that keep their metadata: chunk_id, source,
                    page_start / page_end (so page hits can be checked against the golden set).
  load_corpus       every document in a folder, with chunker = "fixed" | "sentence".
  chunk_parsed      W8 ingest chunkers on a parsed PDF: "sentence-meta" (the shipped one: W7's
                    sentence chunks + section_path) and "heading" (structure-aware; measured, rejected).
                                                                               (src/ingest/chunkers.py)

The shipped collection, capstone_chunks_v2, is "sentence-meta", 500 characters: ADR 0003 §8.
Tests: tests/test_rag.py (chunking), tests/test_ingest.py (W8 chunkers), tests/test_m2_layout.py.
"""
from src.ingest.chunkers import INGEST_CHUNKERS, MIN_SECTION_CHARS, chunk_parsed
from src.rag.naive_rag import CHUNKERS, chunk_document, chunk_sentences, chunk_text, doc_slug, load_corpus

DEFAULT_CHUNK_SIZE = 500        # characters; ADR 0003 §3 (W7 grid)
DEFAULT_OVERLAP = 50            # the fixed window only; sentence-aware chunks don't overlap

__all__ = ["CHUNKERS", "INGEST_CHUNKERS", "MIN_SECTION_CHARS", "DEFAULT_CHUNK_SIZE", "DEFAULT_OVERLAP",
           "chunk_text", "chunk_sentences", "chunk_document", "load_corpus", "chunk_parsed", "doc_slug"]
