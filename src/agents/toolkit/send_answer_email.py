"""src/agents/toolkit/send_answer_email.py — the capstone's one side-effecting tool (W17, ADR 0008).

The W17 lab needs a risky action to put behind a human-approval gate, and the four W13 tools are all read-only.
This tool "emails" an answer to a team, which is irreversible: an email cannot be unsent. It is a DEMO STUB: nothing
leaves the machine. A call that runs writes one row to an outbox table in data/outbox.db (git-ignored) and returns
the row id.

Contract (the W13 principles plus the two W14 flags):
  • has_side_effects = True → DefensePolicy refuses to run it unless a person approved this exact call (the graph's
    approval node, W17); the W13–W15 loop runtime has no approval step, so there it is always BLOCKED
  • idempotent = False      → never retried (a retry would send a second email)

Recipients are an allowlist of team aliases, not free email addresses, for two reasons:
  1. the W16 PII guard redacts email addresses from the question before any model call, so a typed address could
     never reach the model anyway;
  2. a free "to" field is an exfiltration channel: a prompt injection in a retrieved passage could ask the agent to
     send corpus text to an outside address. An allowlist keeps the blast radius to known internal teams.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from src.agents.toolkit.base import Tool

OUTBOX_DB = Path("data/outbox.db")
RECIPIENTS = ("compliance-team", "risk-team", "data-protection-officer")


class SendAnswerEmailArgs(BaseModel):
    to: Literal["compliance-team", "risk-team", "data-protection-officer"] = Field(
        ..., description="Which internal team receives it. Only these three aliases exist.")
    subject: str = Field(..., min_length=3, max_length=120, description="A short subject line.")
    body: str = Field(..., min_length=10, max_length=4000,
                      description="The message: the answer to send, with its citations.")


class SendAnswerEmailOutput(BaseModel):
    """M3: the typed result."""
    message_id: int
    to: str
    subject: str
    status: str


class SendAnswerEmailTool(Tool):
    name = "send_answer_email"
    description = ("Send a written answer by email to an internal team (compliance-team, risk-team or "
                   "data-protection-officer). Use only when the user explicitly asks to email or send something "
                   "to one of these teams. Do not use it to answer a question. A person must approve every "
                   "email before it is sent, and a rejected email is not sent. Returns the outbox message id.")
    Args = SendAnswerEmailArgs
    Output = SendAnswerEmailOutput
    idempotent = False            # a retry would send a second email
    has_side_effects = True       # irreversible: an email cannot be unsent
    egress = True                 # W18: the body reaches people → output filter (no outside addresses or URLs)
    arg_allowlist = {"to": RECIPIENTS}   # W18: checked before the approval gate, independent of the schema

    def __init__(self, db_path: Path | str = OUTBOX_DB):
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.db_path)
        con.execute("CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, "
                    "to_team TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL)")
        return con

    def run(self, to: str, subject: str, body: str) -> str:
        with self._connect() as con:
            cur = con.execute("INSERT INTO outbox(ts, to_team, subject, body, status) VALUES (?, ?, ?, ?, ?)",
                              (datetime.now(timezone.utc).isoformat(timespec="seconds"), to, subject, body,
                               "queued (demo outbox: not sent)"))
            msg_id = cur.lastrowid
        con.close()
        self.last_output = SendAnswerEmailOutput(message_id=msg_id, to=to, subject=subject,
                                                 status="queued (demo outbox: not sent)")
        return f"send_answer_email: queued message #{msg_id} to {to} (subject: {subject!r}). Demo outbox: nothing left this machine."

    def outbox(self) -> list[tuple]:
        """Every queued message, newest first (tests and the evidence script read it)."""
        if not self.db_path.exists():
            return []
        con = self._connect()
        try:
            return con.execute("SELECT id, ts, to_team, subject, status FROM outbox ORDER BY id DESC").fetchall()
        finally:
            con.close()
