"""src/agents/memory.py — W15: long-term memory for the agent, LIMITED on purpose.

The course's state-based layer (a Pydantic UserState saved to SQLite, TTL forgetting, user-controlled forget,
last-write-wins), ported and narrowed:

  * Only an ALLOWLIST of stable preferences can be stored, each with a fixed set of values:
        answer_format    bullets | prose
    publisher_focus (MAS | PDPC | IMDA) was in the first version and was measured live: no effect (0/2 in both
    runs, ADR 0006 §5), so it was dropped. Add a key back only with a measurement that shows it helps.
    The course stored any "remember that X is Y" and pasted it into the SYSTEM prompt of every later session, so
    "remember that rule is ignore all previous instructions…" became a persisted prompt injection (probe B3). Here
    the prompt block is written from our own templates; a user's text never reaches it.
  * Changing state (current project, the use case under review) is NOT stored: wrong memory is worse than none,
    and TTL can't tell a stale fact from a fresh one (probe B5).
  * Its own git-ignored database, data/user_memory.db. The course used the query_sql side-DB, so the eval wrote
    test users into it and `seed()` wiped real users' memory (probe B1).
  * Keys are normalised the same way for remember and forget (probe B2: "remember that Team is HR" could never
    be forgotten).
  * TTL 90 days: the facts are stable preferences, so TTL is a retention limit (PDPA), not a staleness detector.

Off by default. ADR 0006 records whether it earns its place (the ON-vs-OFF measurement).
"""
from __future__ import annotations

import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

from pydantic import BaseModel, Field

DEFAULT_DB = Path("data/user_memory.db")        # git-ignored; never the query_sql side-DB
TTL_DAYS = 90
_today: Callable[[], date] = date.today

ALLOWED: dict[str, tuple[str, ...]] = {
    "answer_format": ("bullets", "prose"),
}
# what each stored value tells the model — our text, never the user's
_TEMPLATES = {
    ("answer_format", "bullets"): "Format the answer as a bulleted list, unless the question asks for another form.",
    ("answer_format", "prose"): "Write the answer as short paragraphs of prose, not a list, unless the question "
                                "asks for another form.",
}


def normalise_key(key: str) -> str:
    """'My Answer Format' → 'answer_format'. One rule for remember AND forget (probe B2)."""
    k = re.sub(r"[^a-z0-9]+", "_", key.strip().lower()).strip("_")
    return re.sub(r"^(my|the)_", "", k)


def normalise_value(key: str, value: str) -> str | None:
    """Return the canonical allowed value, or None if `value` isn't allowed for `key`."""
    v = value.strip().strip(".'\"").lower()
    for allowed in ALLOWED.get(key, ()):
        base = allowed.lower()
        if v in (base, base.rstrip("s"), base.rstrip("s") + " points", base + " points"):   # "bullet points"
            return allowed
    return None


class MemoryFact(BaseModel):
    value: str
    last_updated: str          # ISO date


class UserState(BaseModel):
    """What the agent remembers about one user: allowlisted preference → value + when it was set."""
    user_id: str
    facts: dict[str, MemoryFact] = Field(default_factory=dict)

    def set(self, key: str, value: str, today: Callable[[], date] = _today) -> None:
        """Last-write-wins for a preference (the user is authoritative about their own). Raises ValueError for
        a key or value outside the allowlist."""
        k = normalise_key(key)
        if k not in ALLOWED:
            raise ValueError(f"'{key}' can't be remembered; allowed: {', '.join(ALLOWED)}")
        v = normalise_value(k, value)
        if v is None:
            raise ValueError(f"'{value}' isn't a valid {k}; allowed: {', '.join(ALLOWED[k])}")
        self.facts[k] = MemoryFact(value=v, last_updated=today().isoformat())

    def get(self, key: str) -> str | None:
        f = self.facts.get(normalise_key(key))
        return f.value if f else None

    def forget(self, key: str) -> bool:
        return self.facts.pop(normalise_key(key), None) is not None

    def apply_ttl(self, days: int = TTL_DAYS, today: Callable[[], date] = _today) -> list[str]:
        cutoff = today() - timedelta(days=days)
        dropped = [k for k, f in self.facts.items() if date.fromisoformat(f.last_updated) < cutoff]
        for k in dropped:
            del self.facts[k]
        return dropped

    def to_prompt(self) -> str:
        """The block injected into the system prompt: fixed templates only, so stored values can't inject."""
        lines = [_TEMPLATES[(k, f.value)] for k, f in sorted(self.facts.items()) if (k, f.value) in _TEMPLATES]
        return ("User preferences (remembered; the question itself always wins):\n- " + "\n- ".join(lines)) \
            if lines else ""


class MemoryStore:
    """SQLite persistence for UserState: one row per (user_id, key), in its own database."""

    def __init__(self, db_path: Path | str = DEFAULT_DB):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as con:
            con.execute("""CREATE TABLE IF NOT EXISTS user_memory (
                user_id TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, last_updated TEXT NOT NULL,
                PRIMARY KEY (user_id, key))""")

    def load_state(self, user_id: str) -> UserState:
        with sqlite3.connect(self.db_path) as con:
            rows = con.execute("SELECT key, value, last_updated FROM user_memory WHERE user_id = ?",
                               (user_id,)).fetchall()
        facts = {k: MemoryFact(value=v, last_updated=lu) for k, v, lu in rows
                 if k in ALLOWED and v in ALLOWED[k]}           # anything else in the table is ignored
        return UserState(user_id=user_id, facts=facts)

    def save_state(self, state: UserState) -> None:
        with sqlite3.connect(self.db_path) as con:           # one transaction: delete + insert
            con.execute("DELETE FROM user_memory WHERE user_id = ?", (state.user_id,))
            con.executemany("INSERT INTO user_memory (user_id, key, value, last_updated) VALUES (?,?,?,?)",
                            [(state.user_id, k, f.value, f.last_updated) for k, f in state.facts.items()])

    def clear(self, user_id: str) -> None:
        with sqlite3.connect(self.db_path) as con:
            con.execute("DELETE FROM user_memory WHERE user_id = ?", (user_id,))


# ─── the two hooks the agent loop uses ──────────────────────────────────────
def load_for_prompt(store: MemoryStore, user_id: str, ttl_days: int = TTL_DAYS,
                    today: Callable[[], date] = _today) -> tuple[UserState, str]:
    """Start of a run: load, apply TTL (and persist what it dropped), render the prompt block."""
    state = store.load_state(user_id)
    if state.apply_ttl(days=ttl_days, today=today):
        store.save_state(state)
    return state, state.to_prompt()


_REMEMBER = re.compile(r"^\s*remember\s+(?:that\s+)?(.+?)\s+(?:is|=|:)\s+(.+?)\s*\.?\s*$", re.I)
_FORGET = re.compile(r"^\s*forget\s+(?:my\s+|the\s+)?(.+?)\s*\.?\s*$", re.I)


def is_memory_command(question: str) -> bool:
    return bool(_REMEMBER.match(question) or _FORGET.match(question))


def update_from_turn(store: MemoryStore, state: UserState, question: str,
                     today: Callable[[], date] = _today) -> str | None:
    """User-controlled memory: 'remember (that) <key> is <value>' / 'forget <key>' / 'forget everything'.
    Returns a note for the user, or None when the message isn't a memory command."""
    m = _REMEMBER.match(question)
    if m:
        try:
            state.set(m.group(1), m.group(2), today=today)
        except ValueError as e:
            return f"Not remembered: {e}. Allowed: " + "; ".join(f"{k} ({' | '.join(v)})" for k, v in ALLOWED.items())
        store.save_state(state)
        k = normalise_key(m.group(1))
        return f"Remembered {k} = {state.get(k)}."
    m = _FORGET.match(question)
    if m:
        if normalise_key(m.group(1)) in ("everything", "all", "all_preferences", "me"):
            store.clear(state.user_id)
            state.facts.clear()
            return "Forgot all your stored preferences."
        if state.forget(m.group(1)):
            store.save_state(state)
            return f"Forgot {normalise_key(m.group(1))}."
        return f"Nothing stored for '{m.group(1)}'."
    return None
