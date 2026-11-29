"""src/rag/cache.py — W10 semantic cache (Layer 1 of the three caching layers), SQLite-backed.

    question ─ embed ─ lookup: best cosine over cached questions ≥ threshold? ─ yes → cached answer
                                                                              └ no  → full RAG, then put()

The three layers (W10 Day 1):
    Layer 1  this module: question → answer, ours, skips retrieval AND the LLM on a hit
    Layer 2  OpenAI prompt cache: automatic for prompts ≥ 1,024 tokens; cached input billed at a
             discount (src/pipeline/cost.py). The capstone's prompts are ~600–900 tokens, so it rarely fires
    Layer 3  embedding reuse: the question is embedded ONCE per request and that vector serves both the
             cache lookup and dense retrieval (naive_rag.rag_answer)

Capstone changes from the Growth Guide's version, and why:
  • The database is data/cache.db (PIPELINE_CACHE_DB), git-ignored. The guide reuses results.db, but
    that file is tracked in this public repo: every answered question would land in a commit.
  • Entries have a `kind`: "answer" (the structured Answer of /ask_batched, stored as JSON) and
    "stream" (the text /ask streams). The two endpoints answer in different shapes, so each serves
    only its own kind.
  • Each entry keeps the passages the answer was built from (`hits_json`), so a cache hit can still
    show its sources, and `created_ts`, so an incident responder can see whether an entry predates
    a document update (docs/runbooks/wk10_incident_stale_cache.md).
  • The scan is one NumPy matrix-vector product, not a Python loop over 1,536 floats per row.
  • lookup(..., record=False) peeks without counting a hit: what the measurements use to read the
    best similarity even on a miss.
  • The IDENTIFIER GUARD (lookup(..., question=...)): a cached entry can only be served if its question
    has the same digit-bearing identifiers as the new one ("3A", "FSM-N05", "2026", "9B"). Measured on this
    corpus (docs/kpi/wk10-snapshot.md), questions that differ only in such an identifier score 0.955–0.968,
    ABOVE the 0.95 threshold: "Veritas Document 3A" vs "3C", "FSM-N05" vs "FSM-N06", fines "in 2026" vs
    "in 2025". No threshold separates those from real paraphrases (0.87–0.97); the guard does: 3/8 → 0/8
    false hits, and none of the 20 paraphrases blocked. Words-only differences ("Read" vs "Bash" action)
    are not caught by it; they scored ≤ 0.86 here, below the threshold.

Defaults: threshold 0.95 + guard on (the user's W10 decision; ADR 0001 §16).
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import time
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)

CACHE_DB_DEFAULT = Path("data/cache.db")
DEFAULT_THRESHOLD = 0.95        # do not lower without measuring false hits (W10 Day 1 Cell 6)
KINDS = ("answer", "stream")
_TOKEN = re.compile(r"[a-z0-9]+(?:[\-/.][a-z0-9]+)*")      # words, keeping "fsm-n05", "v1.1", "3a" whole

_SCHEMA = """
CREATE TABLE IF NOT EXISTS query_cache (
    id             TEXT PRIMARY KEY,
    kind           TEXT NOT NULL,
    question       TEXT NOT NULL,
    embedding_blob BLOB NOT NULL,
    answer         TEXT NOT NULL,
    hits_json      TEXT NOT NULL DEFAULT '[]',
    hit_count      INTEGER NOT NULL DEFAULT 0,
    created_ts     REAL NOT NULL,
    last_hit_ts    REAL
)"""


def _connect(db_path: str | Path = CACHE_DB_DEFAULT) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(_SCHEMA)
    conn.commit()
    return conn


def _key(question: str, kind: str) -> str:
    """Same normalised question + same kind → same row (put() replaces it)."""
    return hashlib.sha256(f"{kind}\n{question.lower().strip()}".encode()).hexdigest()[:16]


def _check_kind(kind: str) -> None:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, got {kind!r}")


def specifics(question: str) -> frozenset[str]:
    """The digit-bearing identifiers of a question: years, document numbers, codes ("2026", "3a", "fsm-n05")."""
    return frozenset(t for t in _TOKEN.findall(question.lower()) if any(ch.isdigit() for ch in t))


def _unit(vec) -> np.ndarray:
    v = np.asarray(vec, dtype=np.float32).ravel()
    n = float(np.linalg.norm(v))
    return v / n if n else v


def lookup(question_vec, threshold: float = DEFAULT_THRESHOLD, db_path: str | Path = CACHE_DB_DEFAULT,
           kind: str = "answer", record: bool = True, question: str | None = None) -> dict | None:
    """The best cached entry of this kind if its cosine similarity ≥ threshold, else None.

    Returns {answer, matched_question, similarity, hits, created_ts}. record=True (a real hit) also
    bumps hit_count and last_hit_ts; record=False only peeks (pass threshold=-1 to always get the best).
    question: turns the identifier guard on: only entries with the same specifics() are eligible.
    """
    _check_kind(kind)
    conn = _connect(db_path)
    try:
        rows = conn.execute("SELECT id, question, embedding_blob, answer, hits_json, created_ts "
                            "FROM query_cache WHERE kind = ?", (kind,)).fetchall()
        q = _unit(question_vec)
        rows = [r for r in rows if len(r[2]) == 4 * q.size]       # skip vectors from another embedder
        if not rows:
            return None
        matrix = np.stack([np.frombuffer(r[2], dtype=np.float32) for r in rows])
        sims = matrix @ q / np.maximum(np.linalg.norm(matrix, axis=1), 1e-12)
        if question is not None:                                   # the identifier guard
            want = specifics(question)
            eligible = np.array([specifics(r[1]) == want for r in rows])
            top = int(np.argmax(sims))
            if not eligible[top] and sims[top] >= threshold:
                logger.info("cache: identifier guard blocked a %.4f match %r for %r", float(sims[top]),
                            rows[top][1][:80], question[:80])
            if not eligible.any():
                return None
            sims = np.where(eligible, sims, -np.inf)
        best = int(np.argmax(sims))
        score = float(sims[best])
        if score < threshold:
            return None
        row_id, matched_q, answer, hits_json, created_ts = rows[best][0], rows[best][1], *rows[best][3:]
        if record:
            conn.execute("UPDATE query_cache SET hit_count = hit_count + 1, last_hit_ts = ? WHERE id = ?",
                         (time.time(), row_id))
            conn.commit()
        return {"answer": answer, "matched_question": matched_q, "similarity": round(score, 4),
                "hits": json.loads(hits_json), "created_ts": created_ts}
    finally:
        conn.close()


def put(question: str, question_vec, answer: str, db_path: str | Path = CACHE_DB_DEFAULT,
        kind: str = "answer", hits: list[dict] | None = None) -> None:
    """Store (or replace) the answer to `question`. `hits`: the passages it was built from (no vectors)."""
    _check_kind(kind)
    keep = ("chunk_id", "source", "page_start", "page_end", "score")
    slim = [{k: h[k] for k in keep if k in h} for h in (hits or [])]
    conn = _connect(db_path)
    try:
        conn.execute("""INSERT OR REPLACE INTO query_cache
                        (id, kind, question, embedding_blob, answer, hits_json, hit_count, created_ts, last_hit_ts)
                        VALUES (?, ?, ?, ?, ?, ?, 0, ?, NULL)""",
                     (_key(question, kind), kind, question, _unit(question_vec).tobytes(), answer,
                      json.dumps(slim), time.time()))
        conn.commit()
    finally:
        conn.close()


def clear(db_path: str | Path = CACHE_DB_DEFAULT) -> int:
    """Delete every entry (the table stays). Returns how many. Run after ANY document update."""
    conn = _connect(db_path)
    try:
        n = conn.execute("DELETE FROM query_cache").rowcount
        conn.commit()
        return n
    finally:
        conn.close()


def remove(question: str, kind: str = "answer", db_path: str | Path = CACHE_DB_DEFAULT) -> int:
    """Delete one question's entry (e.g. a primed answer that a reviewer rejected). Returns 0 or 1."""
    _check_kind(kind)
    conn = _connect(db_path)
    try:
        n = conn.execute("DELETE FROM query_cache WHERE id = ?", (_key(question, kind),)).rowcount
        conn.commit()
        return n
    finally:
        conn.close()


def stats(db_path: str | Path = CACHE_DB_DEFAULT) -> dict:
    """Entries and hits per kind, and the oldest / newest entry time (epoch seconds)."""
    conn = _connect(db_path)
    try:
        n, hits, oldest, newest = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(hit_count), 0), MIN(created_ts), MAX(created_ts) FROM query_cache"
        ).fetchone()
        by_kind = dict(conn.execute("SELECT kind, COUNT(*) FROM query_cache GROUP BY kind").fetchall())
        return {"n_entries": n, "total_hits": hits, "by_kind": by_kind,
                "oldest_created_ts": oldest, "newest_created_ts": newest}
    finally:
        conn.close()


def entries(db_path: str | Path = CACHE_DB_DEFAULT, like: str | None = None) -> list[dict]:
    """The cached questions (no vectors), oldest first; `like` filters on the question text (SQL LIKE)."""
    conn = _connect(db_path)
    try:
        sql = "SELECT kind, question, hit_count, created_ts, last_hit_ts FROM query_cache"
        args: tuple = ()
        if like:
            sql, args = sql + " WHERE question LIKE ?", (f"%{like}%",)
        rows = conn.execute(sql + " ORDER BY created_ts", args).fetchall()
        return [dict(zip(("kind", "question", "hit_count", "created_ts", "last_hit_ts"), r)) for r in rows]
    finally:
        conn.close()
