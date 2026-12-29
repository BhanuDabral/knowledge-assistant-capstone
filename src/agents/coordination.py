"""src/agents/coordination.py — W21: coordination defenses for the single-agent tool chain (ADR 0001 §28).

The capstone is one agent (W19, ADR 0001 §26), so there are no agents to deadlock each other. Its tool chain still
has the three coordination failures, at a smaller scale:

    failure (W21)         where it shows up in this agent                     defense (this module + graph.py)
    cascade               tool B trusts tool A's output: get_passage_context  provenance(): the chunk id must come
                          reads a chunk id no search returned in this run,    from an ok search_documents /
                          and the cited-id guard then accepts it              get_passage_context step of THIS run
    circular delegation   the router keeps asking for the same call           repeat_call(): an identical call (same
                          (W20: g014, g017 looped to the step budget)          tool, same arguments) is not run again;
                                                                              partial_answer(): the step limit answers
                                                                              from what was gathered
    deadlock (unbounded   a run paused at the approval gate waits for a       ApprovalLease: a paused run holds a
    wait)                 person who never comes: it never ends and its       lease on its approval; past expires_at
                          checkpoint is never freed                           it is auto-rejected and audited

Already in place before W21 and only TESTED here: the per-attempt tool timeout (20 s, M3), retries + circuit
breaker (W14), the 4-step budget and the $0.002 cost cap (W16), the one-retry reflection check (W17), and the
lock that makes two clicks on Approve run a tool once (W17, GraphAgent.resume_events).

Both blocked messages use the W18 shape "[tool BLOCKED by the <check> — …; it was not run …]", so defense_of()
labels the step and the reflection check never retries it.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Callable

APPROVAL_LEASE_S = 15 * 60          # an undecided approval expires after 15 minutes (W21 choice)
_RETRIEVED = re.compile(r"^\[([^\]]+)\] ", re.M)               # "[chunk-id] …" lines (search / context output)
_CITABLE = ("search_documents", "get_passage_context")         # the tools whose output lines carry chunk ids
PROVENANCE_TOOLS = {"get_passage_context": "chunk_id"}        # tool → the argument that must come from a search


def _seen_ids(steps: list[dict]) -> set[str]:
    return {cid for s in steps if s.get("tool") in _CITABLE and s.get("status") == "ok"
            for cid in _RETRIEVED.findall(s.get("observation") or "")}


def provenance(name: str, args: dict, steps: list[dict]) -> str | None:
    """Cascade defense: a chunk id handed to get_passage_context must have been returned by this run's searches.
    → the blocked observation, or None when the call may run."""
    key = PROVENANCE_TOOLS.get(name)
    if key is None:
        return None
    cid = (args or {}).get(key)
    if not isinstance(cid, str) or not cid:
        return None                                   # missing / wrong type: the tool's own schema rejects it
    if cid in _seen_ids(steps):
        return None
    return (f"[{name} BLOCKED by the provenance check — {cid} was not returned by any search in this run; it was "
            "not run. Call search_documents first, then read around a passage it returned.]")


def _call_key(name: str, args: dict) -> str:
    return name + " " + json.dumps(args or {}, sort_keys=True, default=str)


def repeat_call(name: str, args: dict, steps: list[dict]) -> str | None:
    """Circular-loop defense: the same tool with identical arguments already ran in this run.
    Re-running it returns the same result (the tools are read-only and the policy already retried transient
    failures), so it can only burn a step. → the blocked observation, or None."""
    key = _call_key(name, args)
    for i, s in enumerate(steps, 1):
        if _call_key(s.get("tool", ""), s.get("args") or {}) == key:
            return (f"[{name} BLOCKED by the repeat-call check — the same call with the same arguments already ran "
                    f"(step {i}); it was not run again. Answer from the results you have, or say what is missing.]")
    return None


def check(name: str, args: dict, steps: list[dict]) -> str | None:
    """Both checks, cheapest first. → the blocked observation, or None."""
    return repeat_call(name, args, steps) or provenance(name, args, steps)


def partial_answer(head: str, steps: list[dict], limit: int = 600) -> str:
    """The graceful stop (W16 cost cap, W21 step limit): the stop message, then the last usable result, so a run
    that gathered something never ends with nothing."""
    ok = [s for s in steps if s.get("status") == "ok"]
    if not ok:
        return head + " Nothing usable was gathered; please ask a narrower question."
    last = ok[-1]
    obs = last["observation"] if len(last["observation"]) <= limit else last["observation"][:limit] + " …"
    return f"{head}\nPartial answer — the last result ({last['tool']}):\n{obs}"


# ─── the lease (W21 distributed primitive) ──────────────────────────────────
class LeaseExpired(KeyError):
    """Resume after the approval lease ran out: the run was auto-rejected. A KeyError, so W17 callers that treat
    'not waiting' as KeyError keep working; the API answers 410 instead of 404."""


@dataclass
class ApprovalLease:
    """A paused run's claim on its approval: who holds it (the thread), what it is for, and until when.
    W17's lock already makes a decision atomic (one pop, so two clicks cannot run a tool twice); the lease adds the
    case a lock cannot handle: the holder disappears (nobody ever decides). Past expires_at the claim is void."""

    thread_id: str
    tool: str
    args: dict
    max_steps: int
    granted_at: float
    expires_at: float | None                          # None: no expiry (lease_s=None, the pre-W21 behaviour)
    extra: dict = field(default_factory=dict)

    def expired(self, now: float) -> bool:
        return self.expires_at is not None and now >= self.expires_at

    def remaining(self, now: float) -> float | None:
        return None if self.expires_at is None else max(0.0, self.expires_at - now)

    @classmethod
    def grant(cls, thread_id: str, tool: str, args: dict, max_steps: int, lease_s: float | None,
              clock: Callable[[], float] = time.time) -> "ApprovalLease":
        now = clock()
        return cls(thread_id, tool, args, max_steps, now, None if lease_s is None else now + lease_s)

    def as_dict(self, now: float) -> dict:
        return {"tool": self.tool, "args": self.args, "max_steps": self.max_steps,
                "expires_in_s": None if self.expires_at is None else round(self.remaining(now) or 0.0, 1)}
