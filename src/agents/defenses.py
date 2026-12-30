"""src/agents/defenses.py — Failure-Oriented Design, in code (W14).

Five failure categories, five defenses:

    Transient    (429, network blip)        → retry with backoff
    Permanent    (bad args, bad schema)     → fast-fail (do NOT retry)
    Silent       (wrong-but-valid result)   → validation / sanity checks (in the tools + the cited-id guard)
    Cascading    (timeout floods downstream)→ circuit breaker
    Adversarial  (injection, misuse)         → tool permissioning (+ sanitisation: the SQL rails)

`DefensePolicy.guard(tool, call)` wraps a single tool call so one bad tool can't crash the agent, returning
(observation, status) with status ∈ {ok, degraded, blocked}. It never raises.

Ported from the course (AI-RAG W14 Notebook 2), with five changes, each pinned by a test that failed first on
the course code (tests/test_defenses.py, ADR 0009 §4):
  P1  only transient failures count against the breaker — the model's bad arguments say nothing about the
      health of the service behind the tool (course: 3 bad calls locked a healthy database out for 30 s)
  P2  the breaker wraps the whole retry sequence: one tool call = one breaker failure (course: every retry
      counted, so ONE slow call opened the breaker)
  P4  retries honour the tool's own `idempotent` flag (course: a non-idempotent tool was called 3×)
  P5  HALF_OPEN lets exactly one trial call through (course: every caller went through)
  +   permissioning reads the tool contract (`has_side_effects`), not a hard-coded name list, so a new write
      tool is gated by default

W17 (ADR 0008): a side-effecting call runs only with `approved=True`, which only the graph's approval node passes,
after a person approved that exact call. Approved or not, it is never retried (idempotent = False).

M3 (2026-12-28): a per-attempt wall-clock TIMEOUT. `run_with_timeout` gives each attempt `tool.timeout_s`
(default 20 s; `DefensePolicy.timeout_s` overrides). A timed-out attempt raises ToolTimeout, a TimeoutError, so it
is transient: retried with backoff, and repeated timeouts trip the breaker (cascading). Only idempotent tools get a
timeout: abandoning a side-effecting call mid-way would leave its outcome unknown (was the email queued?), so
send_answer_email runs to completion. A timed-out attempt's thread cannot be killed; it finishes in the
background and its result is discarded, which is safe only because the tool is idempotent.
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from typing import Callable


# ─── failure types ──────────────────────────────────────────────────────────
class TransientError(Exception):
    """Temporary — a retry will probably succeed (e.g. network blip)."""


class RateLimited(TransientError):
    """HTTP 429 — transient, back off and retry."""


class PermanentError(Exception):
    """Won't fix itself — retrying is harmful (bad credentials, bad schema/args)."""


_TRANSIENT = (TransientError, TimeoutError, ConnectionError)


def classify(exc: Exception) -> str:
    """Map an exception to a failure category (the diagnostic the week teaches)."""
    if isinstance(exc, _TRANSIENT):
        return "transient"      # timeouts retry, but repeated ones trip the breaker → cascading
    return "permanent"          # PermanentError, and anything unknown: don't blindly retry


# ─── circuit breaker (hand-rolled: CLOSED / OPEN / HALF_OPEN) ────────────────
class CircuitOpen(Exception):
    """Raised when the breaker is open and the call is short-circuited."""


class CircuitBreaker:
    """CLOSED: calls pass; `fail_max` consecutive transient failures → OPEN.
    OPEN: calls are refused at once, until `reset_timeout` has passed → HALF_OPEN.
    HALF_OPEN: exactly one trial call goes through; success → CLOSED, a transient failure → OPEN again.
    This is the cascading-failure defense: stop hammering a dependency that is down."""

    def __init__(self, fail_max: int = 3, reset_timeout: float = 30.0,
                 now: Callable[[], float] = time.monotonic):
        self.fail_max = fail_max
        self.reset_timeout = reset_timeout
        self._now = now
        self.state = "closed"
        self.failures = 0
        self.opened_at = 0.0
        self._trial = False                     # P5: a HALF_OPEN trial call is in flight
        self._lock = threading.Lock()           # /agent runs requests in worker threads

    def _can_attempt(self) -> bool:
        with self._lock:
            if self.state == "open" and self._now() - self.opened_at >= self.reset_timeout:
                self.state = "half_open"
            if self.state == "open":
                return False
            if self.state == "half_open":
                if self._trial:
                    return False                # P5: only one trial at a time
                self._trial = True
            return True

    def record_success(self) -> None:
        with self._lock:
            self.failures, self.state, self._trial = 0, "closed", False

    def record_failure(self) -> None:
        with self._lock:
            self.failures += 1
            if self.state == "half_open" or self.failures >= self.fail_max:
                self.state, self.opened_at = "open", self._now()
            self._trial = False

    def _release(self) -> None:                 # a permanent error: the service answered; no verdict
        with self._lock:
            self._trial = False

    def call(self, fn: Callable[[], str]) -> str:
        if not self._can_attempt():
            raise CircuitOpen(f"circuit open after {self.fail_max} failed calls; retry in {self.reset_timeout:.0f} s")
        try:
            result = fn()
        except _TRANSIENT:
            self.record_failure()               # P1: only a transient failure says the service is unwell
            raise
        except Exception:
            self._release()
            raise
        self.record_success()
        return result


# ─── timeout (M3): a slow attempt becomes a transient failure ──────────────
class ToolTimeout(TimeoutError):
    """An attempt ran past its wall-clock limit."""


_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="tool-call")


def run_with_timeout(fn: Callable[[], str], seconds: float | None) -> str:
    """Run fn with a wall-clock limit. None or 0 → no limit (fn runs in this thread)."""
    if not seconds:
        return fn()
    future = _POOL.submit(fn)
    try:
        return future.result(timeout=seconds)
    except FutureTimeout:
        future.cancel()                       # no effect once started: the attempt finishes in the background
        raise ToolTimeout(f"no result after {seconds:g} s") from None


# ─── retry with exponential backoff (the transient defense) ─────────────────
def retry_with_backoff(fn: Callable[[], str], attempts: int = 3, base: float = 0.2,
                       sleep: Callable[[float], None] = time.sleep) -> str:
    """Retry on transient errors with exponential backoff (0.2 s, 0.4 s, …). PermanentError and any
    other exception are re-raised immediately (fast-fail)."""
    last: Exception | None = None
    for i in range(attempts):
        try:
            return fn()
        except _TRANSIENT as e:
            last = e
            if i < attempts - 1:
                sleep(base * (2 ** i))
    raise last if last else RuntimeError("retry failed")


# ─── the policy that wraps every tool call ──────────────────────────────────
@dataclass
class DefensePolicy:
    retries: int = 3
    breaker_tools: tuple[str, ...] = ("search_documents", "search_web")   # network dependencies that can be down
    fail_max: int = 3
    reset_timeout: float = 30.0
    timeout_s: float | None = None        # M3: overrides each tool's own timeout_s when set
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], float] = time.monotonic
    breakers: dict = field(default_factory=dict)

    def __post_init__(self):
        for t in self.breaker_tools:
            self.breakers.setdefault(t, CircuitBreaker(self.fail_max, self.reset_timeout, self.now))

    def guard(self, tool, call: Callable[[], str], approved: bool = False) -> tuple[str, str]:
        """Run one tool call under the defenses → (observation, status ∈ {ok, degraded, blocked}). Never raises.
        approved (W17): a person approved this exact call at the graph's approval gate."""
        name = getattr(tool, "name", str(tool))
        # 1 · Adversarial → permissioning: a side-effecting tool needs human confirmation (W17), never the model's say-so.
        if getattr(tool, "has_side_effects", False) and not approved:
            return (f"[{name} BLOCKED — a side-effecting action needs human confirmation; it was not run]", "blocked")

        idempotent = getattr(tool, "idempotent", False)
        attempts = self.retries if idempotent else 1                                # P4
        breaker = self.breakers.get(name)
        limit = (self.timeout_s or getattr(tool, "timeout_s", None)) if idempotent else None   # M3

        def attempt() -> str:
            return run_with_timeout(call, limit)

        def with_retries() -> str:
            return retry_with_backoff(attempt, attempts=attempts, sleep=self.sleep)

        try:                                                                         # P2: breaker outside the retries
            return (breaker.call(with_retries) if breaker else with_retries()), "ok"
        except CircuitOpen as e:                                 # 2 · Cascading → fail fast while the service is down
            return f"[{name} unavailable — {e}; answer without it]", "degraded"
        except _TRANSIENT as e:                                  # 3 · Transient, retries used up
            tries = f"after {attempts} attempts" if attempts > 1 else "not retried: the tool is not idempotent"
            return f"[{name} failed (transient: {e}) {tries}; answer without it]", "degraded"
        except Exception as e:                                   # 4 · Permanent → fast-fail, no retry
            return (f"[{name} failed (permanent: {' '.join(str(e).split())}) — not retried; "
                    f"fix the arguments or answer without it]", "degraded")
