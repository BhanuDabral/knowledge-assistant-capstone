"""src/agents/better_tools.py — W20: one agent with better tools (the single-agent path, ADR 0001 §26–27).

W19 measured that 24 of 26 questions need one worker, so the capstone stays a single agent (ADR 0001 §26). W20's
single-agent track asks for 2–3 new tools that close the gaps the eval found, each with a Pydantic schema, a
description written for the model, and its edge cases handled. Two tools, one per gap:

  get_passage_context   KPI 1 / 4. Most W11 task-success failures are cut-off lists: the retrieved chunk ends with
                        "the following principles:" and the list sits in the next chunk (g003, g004, g006, g008,
                        g010, g011, g016). This tool reads the chunks around a passage search_documents returned
                        (its neighbours, or the rest of its section), so the agent can finish the list instead of
                        searching again with new words. Read-only: it scrolls the document's live chunks with the
                        indexed `source` filter and never writes to the collection (no new payload index either).
  escalate_to_human     KPI 8. Until now "escalation" meant approving a side effect only; a question the documents
                        cannot answer had no route to a person (ADR 0004 §M3.9, the M3 improvement plan item 3).
                        This tool opens a review ticket in data/escalations.db (local, git-ignored) and returns its
                        id. It runs without approval (decision 2026-12-29): opening a ticket is internal and
                        undoable (a reviewer closes it), and the table is its own audit log (time, question, reason).

Contract flags, and why:
  get_passage_context   idempotent (a read) · no side effects · untrusted_output (corpus text → separation +
                        quarantine, like search_documents) · no egress (nothing leaves the machine)
  escalate_to_human     idempotent BY DESIGN: an open ticket for the same question and reason is returned, not
                        duplicated, so the DefensePolicy may retry it · has_side_effects False: in this codebase that
                        flag means "a person must approve before it runs" (DefensePolicy, the graph's approval node),
                        and the decision was auto + audit · egress True: the summary reaches a person, so the W18
                        output filter scans it (no outside addresses, links or encoded blobs in a ticket)
"""
from __future__ import annotations

import hashlib
import re
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from src.agents.defenses import PermanentError
from src.agents.toolkit.base import Tool
from src.agents.toolkit.query_sql import DB_PATH
from src.agents.toolkit.search_documents import Passage, as_failure

ESCALATIONS_DB = Path("data/escalations.db")
CHUNK_ID_PATTERN = r"^[a-z0-9][a-z0-9._-]*:p\d+:c\d+$"
_CHUNK_ID = re.compile(r"^(?P<slug>[a-z0-9][a-z0-9._-]*):p(?P<page>\d+):c(?P<idx>\d+)$")
CONTEXT_CHARS = 900          # per chunk (search_documents shows 600: the point here is the part it cut off)
CONTEXT_TOTAL_CHARS = 3600   # per call, so one call cannot flood the prompt (cost cap $0.002, KPI 6)
SECTION_MAX_CHUNKS = 6       # a long section is cut to the chunks nearest the passage
SOURCE_CACHE_S = 300.0       # a document's chunk list is cached this long (W10 updates re-ingest a whole document)
REASONS = ("out_of_scope", "insufficient_evidence", "conflicting_sources", "needs_legal_advice")


# ─── get_passage_context ─────────────────────────────────────────────────────
class GetPassageContextArgs(BaseModel):
    chunk_id: str = Field(..., pattern=CHUNK_ID_PATTERN,
                          description="A chunk id exactly as search_documents returned it, e.g. "
                                      "'feat-principles-final:p14:c55'. Copy it whole; never shorten it.")
    scope: Literal["neighbours", "section"] = Field(
        "neighbours", description="'neighbours' = the chunks just before and after the passage (default; use it "
                                  "for a list or sentence cut off at the end); 'section' = the rest of the "
                                  "passage's section, up to 6 chunks.")
    window: int = Field(1, ge=1, le=3, description="With scope='neighbours': how many chunks on each side (1-3).")


class GetPassageContextOutput(BaseModel):
    """The typed result: the passages in document order; `target` is the chunk asked about."""
    target: str
    source: str
    scope: str
    section_path: str | None = None
    passages: list[Passage] = []
    truncated: bool = False


class GetPassageContextTool(Tool):
    name = "get_passage_context"
    description = (
        "Read the text around a passage that search_documents returned: the chunks just before and after it "
        "(scope='neighbours'), or the rest of its section (scope='section'). Use this when a passage stops "
        "mid-list or mid-sentence (for example it ends with 'the following conditions:' and the list is missing), "
        "or when the answer needs the conditions, definitions or exceptions that surround it. Pass a chunk id "
        "exactly as search_documents returned it. One call is usually enough: after it, answer from what you "
        "have and say what is still missing, rather than searching again. Do NOT use it to search for a topic "
        "(use search_documents first), and do not call it when the passages already answer the question. "
        "Returns passages with chunk ids you can cite.")
    Args = GetPassageContextArgs
    Output = GetPassageContextOutput
    idempotent = True            # a read: same id → same passages
    has_side_effects = False
    untrusted_output = True      # W18: corpus text is data → separation markers + quarantine

    def __init__(self, index, db_path: Path | str = DB_PATH, sources: dict[str, str] | None = None,
                 cache_s: float = SOURCE_CACHE_S):
        self.index = index
        self.db_path = Path(db_path)
        self._sources = dict(sources) if sources else None      # slug → file name (tests pass it)
        self._cache: dict[str, tuple[float, list[dict]]] = {}
        self._cache_s = cache_s
        self._lock = threading.Lock()

    # where a slug's chunks live
    def _source_of(self, slug: str) -> str | None:
        if self._sources is None:
            self._sources = self._load_sources()
        return self._sources.get(slug)

    def _load_sources(self) -> dict[str, str]:
        from src.rag.naive_rag import doc_slug
        names: list[str] = []
        if self.db_path.exists():                                 # the metadata table query_sql reads
            con = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True)
            try:
                names = [r[0] for r in con.execute("SELECT source FROM document_metadata")]
            except sqlite3.Error:
                names = []
            finally:
                con.close()
        if not names:                                             # a NumPy index knows its documents
            names = list((getattr(self.index, "meta", None) or {}).get("documents") or [])
        return {doc_slug(n): n for n in names}

    def _chunks_of(self, source: str) -> list[dict]:
        """The document's live chunks, sorted by their position in the document (the :cNN index)."""
        with self._lock:
            hit = self._cache.get(source)
            if hit and time.monotonic() - hit[0] < self._cache_s:
                return hit[1]
        reader = getattr(self.index, "source_chunks", None)
        if reader is None:
            raise PermanentError("this index cannot list a document's chunks")
        try:
            chunks = reader(source)
        except Exception as e:  # noqa: BLE001 - typed for the DefensePolicy (W14)
            raise as_failure(e) from e
        rows = []
        for c in chunks:
            m = _CHUNK_ID.match(str(c.get("chunk_id", "")))
            if m:
                rows.append({**c, "_idx": int(m.group("idx"))})
        rows.sort(key=lambda c: c["_idx"])
        with self._lock:
            self._cache[source] = (time.monotonic(), rows)
        return rows

    def run(self, chunk_id: str, scope: str = "neighbours", window: int = 1) -> str:
        if self.index is None:
            raise PermanentError("retrieval is off (PIPELINE_RAG_INDEX is not set)")
        m = _CHUNK_ID.match(chunk_id)                             # the schema checked the shape already
        slug, idx = m.group("slug"), int(m.group("idx"))
        source = self._source_of(slug)
        if source is None:
            return (f"{self.name} error: no document has the id prefix {slug!r}. Use a chunk id exactly as "
                    "search_documents returned it.")
        chunks = self._chunks_of(source)
        pos = next((i for i, c in enumerate(chunks) if c["chunk_id"] == chunk_id), None)
        if pos is None:
            return (f"{self.name} error: {chunk_id!r} is not a live chunk of {source} (mistyped, or replaced by "
                    "a document update). Search again with search_documents.")
        target = chunks[pos]
        section = target.get("section_path")
        note = ""
        if scope == "section" and section:
            same = [i for i, c in enumerate(chunks) if c.get("section_path") == section]
            same.sort(key=lambda i: (abs(i - pos), i))            # nearest first, then keep document order
            picked = sorted(same[:SECTION_MAX_CHUNKS])
            if len(same) > SECTION_MAX_CHUNKS:
                note = f" (section has {len(same)} chunks; the {SECTION_MAX_CHUNKS} nearest are shown)"
        else:
            if scope == "section":
                note = " (no section label on this index: showing neighbours instead)"
                scope = "neighbours"
            picked = list(range(max(0, pos - window), min(len(chunks), pos + window + 1)))
        passages, used, truncated = [], 0, False
        for i in picked:
            c = chunks[i]
            text = " ".join(str(c.get("text", "")).split())[:CONTEXT_CHARS]
            if used + len(text) > CONTEXT_TOTAL_CHARS:
                truncated = True
                break
            used += len(text)
            passages.append(Passage(chunk_id=c["chunk_id"], source=c.get("source", source),
                                    page_start=c.get("page_start"), page_end=c.get("page_end"), text=text))
        self.last_output = GetPassageContextOutput(target=chunk_id, source=source, scope=scope,
                                                   section_path=section, passages=passages, truncated=truncated)
        lines = [f"{self.name}: {len(passages)} passages around {chunk_id} ({scope}"
                 + (f", section {section!r}" if scope == "section" else "") + f"){note}, in document order"]
        for p in passages:
            pages = f"p.{p.page_start}" + (f"–{p.page_end}" if p.page_end not in (None, p.page_start) else "")
            mark = " (the passage asked about)" if p.chunk_id == chunk_id else ""
            lines.append(f"[{p.chunk_id}] {p.source} {pages}{mark}: {p.text}")
        if truncated:
            lines.append(f"(cut at {CONTEXT_TOTAL_CHARS} characters)")
        return "\n".join(lines)


# ─── escalate_to_human ──────────────────────────────────────────────────────
class EscalateToHumanArgs(BaseModel):
    question: str = Field(..., min_length=5, max_length=500, description="The user's question, as asked.")
    reason: Literal["out_of_scope", "insufficient_evidence", "conflicting_sources", "needs_legal_advice"] = Field(
        ..., description="out_of_scope = not covered by the 15 publications; insufficient_evidence = you searched "
                         "and the passages do not answer it; conflicting_sources = passages contradict each "
                         "other; needs_legal_advice = the user wants advice on their own legal position.")
    summary: str = Field(..., min_length=10, max_length=800,
                         description="One to three sentences: what you searched, what you found (chunk ids) and "
                                     "what is missing. No links and no personal data.")


class EscalateToHumanOutput(BaseModel):
    ticket_id: int
    reason: str
    status: str
    new: bool = Field(..., description="False when an open ticket for the same question and reason already existed.")


class EscalationLog:
    """data/escalations.db: one row per ticket. The table is the audit log (time, question, reason, summary).

    W21 (stretch primitive, ADR 0001 §28): open_ticket checks for an open ticket and then inserts. Two requests at
    once (the API serves requests in parallel threads) could both pass the check and open two tickets for one
    question. With lock=True (the default) the check and the insert run inside BEGIN IMMEDIATE: SQLite's write lock
    is taken before the check, so the second request waits (up to the 5 s busy timeout) and then finds the first
    one's ticket. lock=False is the pre-W21 code path, kept for the drill's "before" arm."""

    def __init__(self, db_path: Path | str = ESCALATIONS_DB, lock: bool = True):
        self.db_path = Path(db_path)
        self.lock = lock

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.db_path, timeout=5.0)
        con.execute("CREATE TABLE IF NOT EXISTS escalations(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, "
                    "question TEXT NOT NULL, reason TEXT NOT NULL, summary TEXT NOT NULL, status TEXT NOT NULL, "
                    "dedupe_key TEXT NOT NULL)")
        con.execute("CREATE INDEX IF NOT EXISTS escalations_open ON escalations(dedupe_key, status)")
        return con

    @staticmethod
    def key(question: str, reason: str) -> str:
        norm = " ".join(question.lower().split())
        return hashlib.sha256(f"{reason}|{norm}".encode()).hexdigest()[:16]

    def _find_open(self, con: sqlite3.Connection, k: str):
        """The check half of check-then-insert (a separate method so the drill can widen the race window)."""
        return con.execute("SELECT id FROM escalations WHERE dedupe_key = ? AND status = 'open'", (k,)).fetchone()

    def open_ticket(self, question: str, reason: str, summary: str) -> tuple[int, bool]:
        """→ (ticket id, new?). An open ticket with the same question and reason is reused: retries are safe."""
        k = self.key(question, reason)
        con = self._connect()
        try:
            if self.lock:
                con.isolation_level = None                    # manual transaction control
                con.execute("BEGIN IMMEDIATE")                # W21: take the write lock BEFORE the check
            try:
                row = self._find_open(con, k)
                if row:
                    out = (int(row[0]), False)
                else:
                    cur = con.execute("INSERT INTO escalations(ts, question, reason, summary, status, dedupe_key) "
                                      "VALUES (?, ?, ?, ?, 'open', ?)",
                                      (datetime.now(timezone.utc).isoformat(timespec="seconds"), question, reason,
                                       summary, k))
                    out = (int(cur.lastrowid), True)
                con.execute("COMMIT") if self.lock else con.commit()
                return out
            except Exception:
                if con.in_transaction:
                    con.execute("ROLLBACK") if self.lock else con.rollback()
                raise
        finally:
            con.close()

    def close(self, ticket_id: int, status: str = "closed") -> bool:
        con = self._connect()
        try:
            with con:
                return con.execute("UPDATE escalations SET status = ? WHERE id = ?", (status, ticket_id)).rowcount == 1
        finally:
            con.close()

    def rows(self, limit: int = 50) -> list[dict]:
        if not self.db_path.exists():
            return []
        con = self._connect()
        con.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in con.execute(
                "SELECT id, ts, question, reason, summary, status FROM escalations ORDER BY id DESC LIMIT ?", (limit,))]
        finally:
            con.close()

    def counts(self) -> dict:
        if not self.db_path.exists():
            return {}
        con = self._connect()
        try:
            return {f"{r}/{s}": n for r, s, n in con.execute(
                "SELECT reason, status, COUNT(*) FROM escalations GROUP BY reason, status ORDER BY reason, status")}
        finally:
            con.close()


class EscalateToHumanTool(Tool):
    name = "escalate_to_human"
    description = (
        "Pass the question to a human reviewer by opening a ticket. Use it only when the documents cannot give a "
        "reliable answer: the question is outside the 15 publications (and is not a web question), "
        "search_documents found nothing relevant after you searched, the passages contradict each other, or the "
        "user asks for legal advice on their own situation. Do NOT use it before you have searched, for a "
        "question the passages answer, or because an answer is only partial: give the partial answer with its "
        "citations instead. Returns a ticket id: tell the user a person will follow up and quote the id.")
    Args = EscalateToHumanArgs
    Output = EscalateToHumanOutput
    idempotent = True            # by design: the same open question + reason returns the same ticket
    has_side_effects = False     # auto + audit (decision 2026-12-29): no approval gate; see the module docstring
    egress = True                # W18: the summary reaches a person → output filter on the arguments

    def __init__(self, db_path: Path | str = ESCALATIONS_DB):
        self.log = EscalationLog(db_path)

    def run(self, question: str, reason: str, summary: str) -> str:
        ticket, new = self.log.open_ticket(question, reason, summary)
        self.last_output = EscalateToHumanOutput(ticket_id=ticket, reason=reason, status="open", new=new)
        return (f"{self.name}: ticket #{ticket} {'opened' if new else 'already open'} ({reason}). A person will "
                "review it. Tell the user their question was passed to a reviewer, quote the ticket number, and "
                "give any partial answer the passages support, with citations.")


BETTER_TOOL_CLASSES = (GetPassageContextTool, EscalateToHumanTool)


def better_tools(index, db_path: Path | str = DB_PATH, escalations_db: Path | str = ESCALATIONS_DB) -> list[Tool]:
    """The two W20 tools, added after the five W13/W17 tools when PIPELINE_AGENT_TOOLS=better."""
    return [GetPassageContextTool(index, db_path), EscalateToHumanTool(escalations_db)]
