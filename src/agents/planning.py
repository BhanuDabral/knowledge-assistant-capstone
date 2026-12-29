"""src/agents/planning.py — the deterministic half of W17's planner-executor (ADR 0008).

Three pieces, all plain code (no model call), used by the graph's plan and reflect nodes:

  needs_planning(q)  the META-DECISION: plan only when the question needs more than one KIND of tool. Planning
                     costs one extra model call before any work, so a one-tool question must skip it (the course's
                     production lesson). The course heuristic counted substrings, so "standards", "handbook" and
                     "understand" each counted as the word "and" and a one-lookup question got a plan (W17 probe P1).
                     Here every signal is a whole-word pattern, grouped by the tool it implies; the rule is
                     "≥ 2 distinct tool intents → plan". Checked on the 20 KPI-5 questions (all one tool → 0 plans)
                     and the W17 multi-step set (all → plan): tests/test_planning.py.
  validate_plan(raw) the model's plan is untrusted text. The course did json.loads() and then TOOLS[name], so
                     prose crashed the graph (P4) and an unknown tool raised KeyError (P3). Here a bad plan is
                     dropped or trimmed, and the run carries on without it.
  reflect(step)      the REFLECTION check after every tool call, deterministic: it catches the silent failures
                     (an empty result, or arguments the tool rejected) and asks for ONE more try. The course's
                     reflect node computed "redo" and then ignored it (P2). It does NOT retry transient failures or
                     an open circuit (W14: answer without the tool) or a blocked call (retrying a refusal would be
                     evasion). An LLM reflection would cost +1 call per step; this costs nothing.

The plan is ADVISORY: it is shown to the think node as guidance, and every call still goes through think → the
approval gate (side-effecting tools) → the DefensePolicy. A plan can never run a tool by itself (the course's
executor ran a planned send_email with no gate: P5).
"""
from __future__ import annotations

import json
import re

MAX_PLAN_STEPS = 4

# whole-word signals, grouped by the tool kind they imply
INTENTS: dict[str, re.Pattern] = {
    "metadata": re.compile(r"\bhow many\b|\bnumber of (?:documents|publications|pages)\b|\bpublished by\b|"
                           r"\bwhich publisher\b|\b(?:most|fewest) pages\b|\blast revised\b|\bwhich version\b|"
                           r"\bwhat version\b|\bpublished in\b|\bcount the\b|\bwhat year\b|\bwhen was\b", re.I),
    "compute": re.compile(r"\bcalculate\b|\bpercent(?:age)?\b|%|\baverage\b|\bsum of\b|\badd (?:the|them|those)\b|"
                          r"\bdifference\b|\bdivided by\b|\bmultipl(?:y|ied)\b|\bratio\b|\bshare of\b", re.I),
    "web": re.compile(r"\blatest\b|\bnews\b|\bthis week\b|\bcurrent price\b|\brecently\b|\bannounced?\b", re.I),
    "content": re.compile(r"\bwhat does\b.{0,80}\bsay\b|\bsummar(?:y|ise|ize)\b|\bexplain\b|\bwhat (?:are|is) the\b"
                          r".{0,40}\b(?:principles?|requirements?|obligations?|safeguards?|steps)\b", re.I),
    "email": re.compile(r"\bemail\b|\bsend (?:it|this|that|a|the)\b.{0,60}\bto\b", re.I),
}


def intents(question: str) -> list[str]:
    """The tool kinds a question signals, in INTENTS order."""
    return [k for k, rx in INTENTS.items() if rx.search(question)]


def needs_planning(question: str) -> bool:
    """The meta-decision: plan when ≥ 2 distinct tool intents are signalled; one kind of tool → no plan."""
    return len(intents(question)) >= 2


def validate_plan(raw: str | None, known_tools: set[str], max_steps: int = MAX_PLAN_STEPS) -> tuple[list[dict], list[str]]:
    """Untrusted model text → (steps [{tool, purpose}], problems). Never raises."""
    problems: list[str] = []
    try:
        data = json.loads(raw or "")
    except (json.JSONDecodeError, TypeError):
        return [], ["the plan was not JSON"]
    items = data.get("steps") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return [], ["the plan had no list of steps"]
    steps: list[dict] = []
    for i, it in enumerate(items, 1):
        tool = it.get("tool") if isinstance(it, dict) else None
        if not isinstance(tool, str) or tool not in known_tools:
            problems.append(f"step {i}: unknown tool {tool!r} dropped")
            continue
        purpose = it.get("purpose", "")
        steps.append({"tool": tool, "purpose": " ".join(str(purpose).split())[:120]})
    if len(steps) > max_steps:
        problems.append(f"plan cut from {len(steps)} to {max_steps} steps (the step budget)")
        steps = steps[:max_steps]
    return steps, problems


def plan_context(steps: list[dict]) -> str:
    """The plan as fixed text for the system prompt (advisory)."""
    lines = [f"{i}. {s['tool']}" + (f" — {s['purpose']}" if s["purpose"] else "") for i, s in enumerate(steps, 1)]
    return ("Suggested plan for this question (advisory: follow it unless a tool result shows a better next step; "
            "each tool call is still checked):\n" + "\n".join(lines))


_EMPTY = re.compile(r"^query_sql: \(0 rows\)|^search_documents: no passages matched", re.M)
_BAD_ARGS = re.compile(r"failed \(permanent:|^query_sql error:|^get_passage_context error:|^\[unknown tool", re.M)


def reflect(step: dict) -> tuple[bool, str]:
    """After a tool call → (retry?, reason). Retry only silent, fixable failures; never blocked or transient ones."""
    status, obs, tool = step["status"], step["observation"], step["tool"]
    if status == "blocked":
        return False, "blocked by a defense or a person: not retried"
    if _EMPTY.search(obs):
        return True, (f"{tool} returned nothing. Check the arguments once (e.g. the exact stored value, or a "
                      "broader query); if it is still empty, say the data does not contain it.")
    if status == "degraded" and _BAD_ARGS.search(obs):
        return True, f"{tool} rejected the call. Fix the tool name or arguments once, or answer without it."
    if status == "degraded":
        return False, "the tool is unavailable (transient or circuit open): answer without it"
    return False, "ok"
