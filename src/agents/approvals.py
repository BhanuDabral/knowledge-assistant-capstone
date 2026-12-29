"""src/agents/approvals.py — the human-approval audit trail (W17, ADR 0008).

Every decision a person makes at the approval gate is written here: who asked, who decided, which tool, the exact
arguments, the decision, when, and the run (thread) it belongs to. Compliance (W28) needs to be able to answer
"who allowed this action, when, and on what exact input?" after the fact, so a row is written for EVERY decision,
including rejections and decisions the gate did not understand (recorded as given, then treated as a rejection).

Where it lives, and why not where the course put it (W17 Notebook 2 used data/capstone_side.db):
  • its own file, data/approval_log.db (git-ignored, local only): the side-DB is rebuilt by scripts/seed_db.py, and
    W15 already lost a table that shared a rebuilt DB; an audit log must survive a reseed;
  • the agent's query_sql tool opens only the side-DB, and its authorizer allows document_metadata only, so the
    model cannot read who approved what (the same rule as W13's audit_log).

The gate writes the row itself, inside the approval node, after the decision is known. The course logged from a
separate helper that the gate never called, so an approved send left no audit row (W17 probe P7).
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

APPROVAL_DB = Path("data/approval_log.db")

_SCHEMA = """CREATE TABLE IF NOT EXISTS approval_log(
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           TEXT NOT NULL,          -- UTC, ISO 8601, when the decision was recorded
    thread_id    TEXT NOT NULL,          -- the paused run it resumed (LangGraph thread)
    requested_by TEXT,                   -- user_id of the person who asked the agent (None = anonymous)
    decided_by   TEXT,                   -- user_id of the person who approved or rejected (demo: no login)
    tool_name    TEXT NOT NULL,
    args         TEXT NOT NULL,          -- the exact arguments shown to the approver, as JSON
    decision     TEXT NOT NULL,          -- approved | rejected | expired (W21: the lease ran out, policy)
    raw_decision TEXT NOT NULL           -- what the approver sent, kept verbatim
)"""


class ApprovalLog:
    def __init__(self, db_path: Path | str = APPROVAL_DB):
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.db_path)
        con.execute(_SCHEMA)
        return con

    def record(self, *, thread_id: str, requested_by: str | None, decided_by: str | None, tool_name: str,
               args: dict, decision: str, raw_decision: str) -> int:
        con = self._connect()
        try:
            with con:
                cur = con.execute(
                    "INSERT INTO approval_log(ts, thread_id, requested_by, decided_by, tool_name, args, decision, "
                    "raw_decision) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (datetime.now(timezone.utc).isoformat(timespec="seconds"), thread_id, requested_by, decided_by,
                     tool_name, json.dumps(args, ensure_ascii=False, sort_keys=True), decision, raw_decision))
            return int(cur.lastrowid)
        finally:
            con.close()

    def rows(self, limit: int = 50) -> list[dict]:
        if not self.db_path.exists():
            return []
        con = self._connect()
        con.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in con.execute("SELECT * FROM approval_log ORDER BY id DESC LIMIT ?", (limit,))]
        finally:
            con.close()

    def counts(self) -> dict[str, int]:
        if not self.db_path.exists():
            return {}
        con = self._connect()
        try:
            return dict(con.execute("SELECT decision, COUNT(*) FROM approval_log GROUP BY decision").fetchall())
        finally:
            con.close()
