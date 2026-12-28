"""src/agents/agent_loop.py — the M3 brief's agent loop: the raw (framework-free) loop and its failure defenses.

The loop is src/agents/agent.py (W13, hardened in W14–W18); the defenses are src/agents/defenses.py (W14, + the M3
timeout); intent detection is src/agents/planning.py (W17). This module gathers them under the brief's name. Same
objects, not copies (tests/test_m3_layout.py). The LangGraph version of the same agent is src/agents/graph.py.

What the brief asks of the loop, and where it is:
  Intent classification    planning.intents(question) → the tool kinds a question signals (metadata · compute · web ·
                           content · email); needs_planning() plans when ≥ 2 kinds appear. The router's
                           function-calling choice is the per-step decision.
  Tool selection + run     Agent.step: the router picks a tool from the tool descriptions; Agent._execute runs it
                           under the DefensePolicy (never raises)
  Retry                    retry_with_backoff: transient errors only (429, network, timeout), 0.2 s · 0.4 s …,
                           idempotent tools only
  Timeout                  run_with_timeout: each attempt gets tool.timeout_s (20 s); a timeout is transient (M3)
  Circuit breaker          CircuitBreaker: CLOSED → OPEN after 3 failed calls → HALF_OPEN after 30 s, one trial call
  Max iteration guard      MAX_STEPS = 4 (Agent.run max_steps): the step budget; the graph adds a $0.002 cost cap
  Failure-oriented design  five categories → five defenses (ADR 0005): transient → retry, permanent → fast-fail,
                           silent → validation + the cited-id guard, cascading → breaker, adversarial → permissioning
                           + the W18 injection layers
"""
from src.agents.agent import MAX_STEPS, Agent, build_agent, default_tools, guard_citations
from src.agents.defenses import (CircuitBreaker, CircuitOpen, DefensePolicy, PermanentError, RateLimited,
                                 ToolTimeout, TransientError, classify, retry_with_backoff, run_with_timeout)
from src.agents.planning import INTENTS, intents, needs_planning


def classify_intent(question: str) -> list[str]:
    """The brief's name for planning.intents: the tool kinds a question signals, e.g. ['metadata', 'compute']."""
    return intents(question)


__all__ = ["Agent", "build_agent", "default_tools", "guard_citations", "MAX_STEPS", "DefensePolicy",
           "CircuitBreaker", "CircuitOpen", "retry_with_backoff", "run_with_timeout", "ToolTimeout", "classify",
           "TransientError", "RateLimited", "PermanentError", "INTENTS", "intents", "needs_planning",
           "classify_intent"]
