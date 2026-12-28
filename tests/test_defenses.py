"""W14 — the five defenses (src/agents/defenses.py). Offline: no sleeps, injected clock, no LLM."""
from __future__ import annotations

import pytest
from pydantic import BaseModel

from src.agents.defenses import (CircuitBreaker, CircuitOpen, DefensePolicy, PermanentError, RateLimited,
                                 classify, retry_with_backoff)
from src.agents.toolkit.base import Tool

NO_SLEEP = lambda _: None  # noqa: E731


class _Args(BaseModel):
    x: str = ""


def make_tool(name="search_documents", idempotent=True, side_effects=False):
    t = Tool()
    t.name, t.Args, t.idempotent, t.has_side_effects = name, _Args, idempotent, side_effects
    return t


class Counter:
    """A call that raises `exc` for the first `times` calls, then returns 'ok'."""
    def __init__(self, exc=None, times=0):
        self.exc, self.times, self.n = exc, times, 0

    def __call__(self):
        self.n += 1
        if self.n <= self.times:
            raise self.exc
        return "ok"


# ─── the course's behaviour (kept) ──────────────────────────────────────────
def test_retry_succeeds_after_two_429s():
    call = Counter(RateLimited("429"), times=2)
    assert retry_with_backoff(call, attempts=3, sleep=NO_SLEEP) == "ok" and call.n == 3


def test_permanent_error_fails_fast_and_is_not_retried():
    call = Counter(PermanentError("bad schema"), times=9)
    with pytest.raises(PermanentError):
        retry_with_backoff(call, attempts=3, sleep=NO_SLEEP)
    assert call.n == 1


def test_breaker_opens_after_repeated_timeouts_and_short_circuits():
    cb = CircuitBreaker(fail_max=3, reset_timeout=30, now=lambda: 0.0)
    for _ in range(3):
        with pytest.raises(TimeoutError):
            cb.call(Counter(TimeoutError("slow"), times=1))
    assert cb.state == "open"
    probe = Counter()
    with pytest.raises(CircuitOpen):
        cb.call(probe)
    assert probe.n == 0                                    # short-circuited: never called


def test_classify_names_the_category():
    assert classify(RateLimited()) == "transient" and classify(TimeoutError()) == "transient"
    assert classify(PermanentError()) == "permanent" and classify(ValueError()) == "permanent"


def test_guard_never_raises_and_degrades():
    pol = DefensePolicy(sleep=NO_SLEEP)
    obs, status = pol.guard(make_tool("calculate"), Counter(RuntimeError("boom"), times=9))
    assert status == "degraded" and "boom" in obs


# ─── course bugs (failing first on the course code, then fixed) ──────────────
def test_p1_the_models_bad_arguments_do_not_trip_the_breaker():
    """Permanent errors are the caller's fault, not the downstream's: a healthy service stays CLOSED."""
    cb = CircuitBreaker(fail_max=3, reset_timeout=30, now=lambda: 0.0)
    for _ in range(3):
        with pytest.raises(PermanentError):
            cb.call(Counter(PermanentError("missing 'sql'"), times=1))
    assert cb.state == "closed"


def test_p2_one_tool_call_counts_once_against_the_breaker():
    """Retries inside ONE call are one failure for the breaker; three failed calls open it."""
    pol = DefensePolicy(breaker_tools=("search_documents",), sleep=NO_SLEEP)
    tool, breaker = make_tool("search_documents"), pol.breakers["search_documents"]
    call = Counter(TimeoutError("qdrant timed out"), times=99)
    pol.guard(tool, call)
    assert call.n == 3 and breaker.failures == 1 and breaker.state == "closed"
    pol.guard(tool, call)
    pol.guard(tool, call)
    assert breaker.state == "open"
    before = call.n
    obs, status = pol.guard(tool, call)
    assert status == "degraded" and "circuit open" in obs and call.n == before   # short-circuited


def test_p4_a_non_idempotent_tool_is_not_retried():
    """Retrying is only safe when calling twice is safe: honour the tool's own idempotent flag."""
    pol = DefensePolicy(sleep=NO_SLEEP)
    call = Counter(TimeoutError("gateway timeout (the action may have happened)"), times=1)
    obs, status = pol.guard(make_tool("allocate_id", idempotent=False), call)
    assert call.n == 1 and status == "degraded"


def test_p5_half_open_lets_exactly_one_trial_call_through():
    clock = {"t": 0.0}
    cb = CircuitBreaker(fail_max=3, reset_timeout=30, now=lambda: clock["t"])
    for _ in range(3):
        with pytest.raises(TimeoutError):
            cb.call(Counter(TimeoutError(), times=1))
    clock["t"] = 31.0
    second = Counter()

    def trial():                                  # while the trial runs, a second caller arrives
        with pytest.raises(CircuitOpen):
            cb.call(second)
        return "ok"

    assert cb.call(trial) == "ok" and second.n == 0 and cb.state == "closed"


def test_permissioning_blocks_any_side_effecting_tool_not_a_name_list():
    """Design change: the gate reads the tool contract (has_side_effects), so a new write tool is gated by default."""
    pol = DefensePolicy(sleep=NO_SLEEP)
    call = Counter()
    obs, status = pol.guard(make_tool("flag_document_for_review", idempotent=False, side_effects=True), call)
    assert status == "blocked" and call.n == 0 and "BLOCKED" in obs
