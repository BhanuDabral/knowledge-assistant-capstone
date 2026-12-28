"""src/agents/planner.py — the M3 brief's planner-executor: plan, execute, reflect, stream.

The planning code is src/agents/planning.py (W17); execution and streaming are the LangGraph agent's plan → think
→ tool → reflect nodes (src/agents/graph.py). This module gathers them under the brief's name. Same objects, not
copies (tests/test_m3_layout.py). ADR 0008 has the design and the measurements.

What the brief asks, and where it is:
  Multi-step planning      needs_planning (meta-decision: plan only when ≥ 2 tool kinds are signalled) → the router
                           drafts a plan → validate_plan (known tools only, ≤ MAX_PLAN_STEPS = 4) → plan_context
  Execution workflow       the plan is ADVISORY: it goes into the prompt, and the think → tool loop executes step by
                           step under the DefensePolicy; reflect() checks each result (deterministic, no LLM) and
                           allows one retry per run (MAX_REFLECTIONS = 1) for silent, fixable failures only
  Confidence threshold     the meta-decision threshold (≥ 2 intents → plan) and the reflection rule (retry only an
                           empty or bad-argument result) are the thresholds in code. There is no numeric confidence
                           score that routes an answer to a person; human approval is triggered by the tool contract
                           (has_side_effects), see hitl.py. Recorded as an open item in ADR 0004 §M3.9.
  Transparency + streaming GraphAgent.stream_events: typed events (planning, tool_call, tool_result, guard,
                           reflection, approval_decision, final) served by POST /agent/stream (NDJSON) and shown live in the Streamlit UI
"""
from src.agents.graph import MAX_REFLECTIONS, GraphAgent, build_graph_agent
from src.agents.planning import (INTENTS, MAX_PLAN_STEPS, intents, needs_planning, plan_context, reflect,
                                 validate_plan)

__all__ = ["needs_planning", "intents", "INTENTS", "validate_plan", "plan_context", "reflect", "MAX_PLAN_STEPS",
           "MAX_REFLECTIONS", "GraphAgent", "build_graph_agent"]
