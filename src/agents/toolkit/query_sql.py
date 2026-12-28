"""src/agents/toolkit/query_sql.py — SQL as a tool, safely (W13).

Letting an LLM run SQL is powerful and dangerous. This tool ships the three rails every SQL-as-a-tool needs:

  1. AUDIT LOGGING       — every query (allowed, denied or failed) is written to audit_log
  2. READ-ONLY DEFAULT   — only a single SELECT / WITH…SELECT is permitted
  3. CONSTRAINED UPDATES — writes/DDL (INSERT/UPDATE/DELETE/DROP/…) are denied outright (write access is a
                           W18 topic, behind injection defences and a human-approval step)

Everything runs against the local SQLite side-DB (scripts/seed_db.py), offline, no credentials.
Runbook: docs/runbooks/sql_as_a_tool_safety.md.

Capstone hardening (the course's guard is a keyword check only, ADR 0004):
  • string literals are ignored by the keyword scan, and replace(...) as a function is allowed
    (the course refused LIKE '%Create%' and replace()); REPLACE INTO is still denied
  • queries run on a READ-ONLY connection (mode=ro + PRAGMA query_only), so a write the keyword check
    misses still cannot change the data; only the audit insert uses a writable connection
  • an authorizer lets queries read document_metadata only: the audit log holds every user's requests,
    so the agent must not be able to SELECT it
"""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from src.agents.defenses import TransientError
from src.agents.toolkit.base import Tool

DB_PATH = Path("data/capstone_side.db")

# Statements that change data or schema — denied by the read-only rail.
_FORBIDDEN = {"insert", "update", "delete", "drop", "alter", "create", "replace",
              "truncate", "attach", "detach", "pragma", "vacuum", "reindex",
              "grant", "revoke", "begin", "commit"}
_MAX_ROWS = 50
QUERYABLE_TABLES = frozenset({"document_metadata"})


def _authorizer(action, arg1, arg2, dbname, source):
    """sqlite3 authorizer: plain SELECTs over the queryable tables, and functions; nothing else."""
    if action == sqlite3.SQLITE_READ:
        return sqlite3.SQLITE_OK if arg1 in QUERYABLE_TABLES else sqlite3.SQLITE_DENY
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _strip_comments(sql: str) -> str:
    sql = re.sub(r"--[^\n]*", " ", sql)
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    return sql.strip()


def _strip_literals(sql: str) -> str:
    """Blank out '…' strings and "…" identifiers, so words inside them are not mistaken for statements."""
    sql = re.sub(r"'(?:[^']|'')*'", "''", sql)
    return re.sub(r'"(?:[^"]|"")*"', '""', sql)


def is_read_only(sql: str) -> tuple[bool, str]:
    """Return (ok, reason). Only a single SELECT/WITH…SELECT is allowed."""
    clean = _strip_literals(_strip_comments(sql))
    if not clean:
        return False, "empty query"
    statements = [s for s in clean.split(";") if s.strip()]
    if len(statements) > 1:
        return False, "multiple statements are not allowed"
    first = statements[0].lstrip().split(None, 1)[0].lower()
    if first not in ("select", "with"):
        return False, f"only SELECT queries are allowed (got '{first.upper()}')"
    low = clean.lower()
    words = {m.group(0) for m in re.finditer(r"[a-z_]+", low)
             if not (m.group(0) == "replace" and low[m.end():].lstrip().startswith("("))}   # replace() function
    hit = words & _FORBIDDEN
    if hit:
        return False, f"write/DDL keyword not permitted: {', '.join(sorted(hit))}"
    return True, "ok"


class QuerySqlArgs(BaseModel):
    sql: str = Field(..., description="A single read-only SQL SELECT query over the document_metadata table.")
    purpose: str = Field("", description="One phrase describing what the query is for (recorded in the audit log).")


class QuerySqlOutput(BaseModel):
    """M3: the typed result. decision mirrors the audit log: allowed · denied · error."""
    decision: Literal["allowed", "denied", "error"]
    columns: list[str] = []
    rows: list[list] = []
    capped: bool = False
    reason: str | None = None


class QuerySqlTool(Tool):
    name = "query_sql"
    description = (
        "Run a read-only SQL SELECT against the knowledge base's document-metadata table and return the rows. "
        "Use this for questions about the DOCUMENTS THEMSELVES — how many documents there are, which publisher "
        "issued them, their category, sector, year, issue or revision date, version, page count or chunk count. "
        "Table: document_metadata(id, source, title, publisher, category, sector, year, issued, revised, version, "
        "pages, chunk_count); publisher is one of 'PDPC', 'IMDA', 'MAS', 'AI Verify Foundation & IMDA'. "
        "To find a document by its title, match its most distinctive word, e.g. title LIKE '%Veritas%', not the "
        "whole phrase. A query that returns 0 rows only shows that this query matched nothing, not that the "
        "document is missing: try a broader pattern before saying it isn't there. "
        "Do NOT use it for what the documents SAY (use search_documents) — only their metadata.")
    Args = QuerySqlArgs
    Output = QuerySqlOutput
    idempotent = True            # SELECTs don't change state
    has_side_effects = False     # the audit row is the tool's own record, not a change the user asked for

    def __init__(self, db_path: Path | str = DB_PATH):
        self.db_path = Path(db_path)

    def _audit(self, request: str, sql: str, decision: str, row_count: int | None, error: str | None) -> None:
        con = sqlite3.connect(self.db_path)
        con.execute(
            "INSERT INTO audit_log (ts, actor, request, sql, decision, row_count, error) VALUES (?,?,?,?,?,?,?)",
            (datetime.now(timezone.utc).isoformat(timespec="seconds"), "agent", request, sql, decision,
             row_count, error))
        con.commit()
        con.close()

    def _read_only_connection(self) -> sqlite3.Connection:
        # as_uri() percent-encodes the path (this repo's folder name starts with a space)
        con = sqlite3.connect(f"{self.db_path.resolve().as_uri()}?mode=ro", uri=True)
        con.execute("PRAGMA query_only = ON")
        con.set_authorizer(_authorizer)
        return con

    def run(self, sql: str, purpose: str = "") -> str:
        ok, reason = is_read_only(sql)
        if not ok:
            self._audit(purpose, sql, "denied", None, reason)
            self.last_output = QuerySqlOutput(decision="denied", reason=reason)
            return (f"query_sql DENIED: {reason}. This tool is read-only; write access "
                    f"is not available. (Logged to the audit trail.)")
        try:
            con = self._read_only_connection()
            try:
                cur = con.execute(sql)
                rows = cur.fetchmany(_MAX_ROWS)
                cols = [d[0] for d in cur.description] if cur.description else []
            finally:
                con.close()
        except sqlite3.DatabaseError as e:
            if "not authorized" in str(e) or "prohibited" in str(e):          # the authorizer said no
                reason = f"only these tables can be queried: {', '.join(sorted(QUERYABLE_TABLES))}"
                self._audit(purpose, sql, "denied", None, reason)
                self.last_output = QuerySqlOutput(decision="denied", reason=reason)
                return f"query_sql DENIED: {reason}. (Logged to the audit trail.)"
            self._audit(purpose, sql, "error", None, str(e))
            if "locked" in str(e) or "busy" in str(e):               # W14: transient → the policy retries it
                raise TransientError(f"database busy: {e}") from e
            self.last_output = QuerySqlOutput(decision="error", reason=str(e))
            return f"query_sql error: {e}"                           # a bad query: visible, the model can fix it
        self._audit(purpose, sql, "allowed", len(rows), None)
        self.last_output = QuerySqlOutput(decision="allowed", columns=cols, rows=[list(r) for r in rows],
                                          capped=len(rows) >= _MAX_ROWS)
        if not rows:
            return "query_sql: (0 rows)"
        header = " | ".join(cols)
        body = "\n".join(" | ".join(str(v) for v in r) for r in rows)
        more = "" if len(rows) < _MAX_ROWS else f"\n… (capped at {_MAX_ROWS} rows)"
        return f"{header}\n{'-' * len(header)}\n{body}{more}"
