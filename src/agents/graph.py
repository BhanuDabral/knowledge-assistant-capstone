"""src/agents/graph.py — the /agent loop as a LangGraph StateGraph (W16, ADR 0007).

The same agent as src/agents/agent.py (W13 tools, W14 defenses, W15 memory), with its control flow written as a
graph instead of a for-loop, plus two guardrail nodes the loop never had:

    START → pii_check → memory ─┬─(memory command)──────────────────────────────→ finish → END
                                └→ gate ─┬─(steps used up)→ step_limit → finish
                                         ├─(spent ≥ cap)──→ cost_limit → finish
                                         └→ think ─┬─(final answer)→ finish
                                                   └→ tool → gate …

Deterministic vs agentic: `think` is the only agentic node (the router picks a tool or writes the answer). Every
other node is deterministic code: the PII scrub, memory load, the step and cost gates, tool execution under the
W14 DefensePolicy, and the cited-id guard in `finish`.

What the course's version (W16 Notebook 2) got wrong, and what this file does instead (ADR 0007 §2):
  G1 the iteration guard ended with an EMPTY answer      → step_limit writes the loop's message + stop_reason
  G2 an unknown tool / bad arguments crashed the graph   → tool runs through Agent._execute + DefensePolicy (degraded)
  G3 the PII regex missed SG formats, hit plain numbers  → W8 scrub_pii (regex + Presidio; names only if proper nouns) — measured
  G4 node RetryPolicy re-ran a non-idempotent send       → no RetryPolicy on nodes; retries stay in DefensePolicy,
  G6 its default retry_on skips timeouts, retries 401s     which retries only idempotent tools and uses W14 classify()
  G5 cost was a constant, gated only after a tool        → real cost (router tokens + tool costs), gated before
                                                           every think
Behaviour is meant to be IDENTICAL to Agent.run when no PII is found and the cost cap is not hit: same result dict,
plus graph fields (graph_version, pii_redacted, pii_detector, cost_cap_usd). scripts/graph_equivalence.py checks it.
"""
from __future__ import annotations

import json
import operator
import time
from datetime import date
from typing import Annotated, Any, Callable, TypedDict

from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph

from src.agents.agent import MAX_STEPS, Agent, guard_citations
from src.agents.defenses import DefensePolicy
from src.agents.memory import MemoryStore, is_memory_command, load_for_prompt, update_from_turn
from src.agents.tools import Tool

GRAPH_VERSION = "langgraph"
COST_CAP_USD = 0.002        # ≈ 5× the mean /agent run ($0.00042, W13-W15); over it: a partial answer, no model call
# The question guard's Presidio entities: W8's list (names included). PERSON hits must be proper nouns throughout
# (spaCy POS): measured 2026-12-23, that removes the one false positive in 131 set questions ("Convert" in
# "Convert 90 minutes to hours.", tagged VERB) and keeps real names ("Asha", "John Tan"). Known limits: Presidio
# misses some names ("Ravi wants …"), and public figures named in a question ("Andrew Ng") are redacted too.
QUESTION_ENTITIES = ["PERSON", "EMAIL_ADDRESS", "PHONE_NUMBER", "IBAN_CODE", "CREDIT_CARD"]
STEP_LIMIT_MSG = "(stopped after the maximum number of steps — I couldn't reach a final answer safely.)"


class AgentState(TypedDict, total=False):
    question: str                                     # as typed; replaced by the redacted text in pii_check
    user_id: str | None
    max_steps: int
    context: str                                      # W15 memory block for the system prompt
    memory_used: bool
    memory_note: str | None
    pii_redacted: list[str]                           # placeholder types, e.g. ["EMAIL", "NRIC"]
    pii_detector: str                                 # "regex+presidio" | "regex" (Presidio not installed)
    steps: Annotated[list[dict], operator.add]        # reducer: each tool node APPENDS its step
    history: Annotated[list[dict], operator.add]      # OpenAI-style assistant/tool turns, appended
    iters: int                                        # tool calls made (overwrite)
    cost: float                                       # running total (overwrite: the node returns the new total)
    prompt_tokens: int
    answer: str | None
    stop_reason: str | None
    dropped_citations: list[str]                      # set by finish (the cited-id guard)
    pending_call: tuple[str, dict] | None             # think → tool hand-off: (tool name, arguments)


# ─── the PII detector, loaded once ────────────────────────────────────────────
_analyzer: Any = None
_detector: str | None = None


def pii_detector(mode: str = "auto") -> tuple[Any, str]:
    """(analyzer or None, name). auto = Presidio if it is installed (requirements-ingest.txt), else W8's regex leg."""
    global _analyzer, _detector
    if mode == "regex":
        return None, "regex"
    if _detector is None:
        try:
            from src.ingest.pii import get_analyzer
            _analyzer, _detector = get_analyzer(), "regex+presidio"
        except Exception:  # noqa: BLE001 - ImportError, or the spaCy model missing
            _analyzer, _detector = None, "regex"
    return _analyzer, _detector


def scrub_question(question: str, mode: str = "auto") -> tuple[str, list[str], str]:
    """→ (redacted question, sorted placeholder types, detector name)."""
    from src.ingest.pii import scrub_pii
    analyzer, name = pii_detector(mode)
    r = scrub_pii(question, use_presidio=analyzer is not None, analyzer=analyzer, entities=QUESTION_ENTITIES,
                  require_propn=True)
    return r.text, r.types, name


class GraphAgent:
    """Drop-in for Agent: same constructor, same run() signature, same result dict (plus graph fields)."""

    def __init__(self, tools: list[Tool], router: Any, policy: DefensePolicy | None = None,
                 memory: MemoryStore | None = None, today: Callable[[], date] | None = None,
                 cost_cap_usd: float = COST_CAP_USD, pii_mode: str = "auto"):
        self._loop = Agent(tools, router, policy=policy, memory=memory, today=today)   # reuse _execute as-is
        self.tools, self.by_name, self.router = tools, self._loop.by_name, router
        self.policy, self.memory, self.today = policy, memory, today
        self.cost_cap_usd = cost_cap_usd
        self.pii_mode = pii_mode
        self.graph = self._build()

    # ─── nodes: each returns a PARTIAL update ─────────────────────────────────
    def _pii_check(self, s: AgentState) -> dict:                                  # deterministic
        text, types, name = scrub_question(s["question"], self.pii_mode)
        return {"question": text, "pii_redacted": types, "pii_detector": name}

    def _memory(self, s: AgentState) -> dict:                                     # deterministic
        if self.memory is None or not s.get("user_id"):
            return {}
        clock = {"today": self.today} if self.today else {}
        state, context = load_for_prompt(self.memory, s["user_id"], **clock)
        out: dict = {"context": context, "memory_used": bool(context)}
        if is_memory_command(s["question"]):                                      # no model call, no tool
            note = update_from_turn(self.memory, state, s["question"], **clock)
            out.update(memory_note=note, answer=note or "", stop_reason="final")
        return out

    def _think(self, s: AgentState) -> dict:                                      # AGENTIC: the router decides
        extra = {"context": s["context"]} if s.get("context") else {}
        d = self.router.route(s["question"], self.tools, s.get("history", []), **extra)
        out: dict = {"prompt_tokens": s.get("prompt_tokens", 0) + (d.usage or {}).get("prompt_tokens", 0),
                     "cost": s.get("cost", 0.0) + d.cost_usd}
        if d.final is not None:
            out.update(answer=d.final, stop_reason="final")
        else:
            out["pending_call"] = d.tool_call                                     # handed to the tool node
        return out

    def _tool(self, s: AgentState) -> dict:                                       # deterministic: DefensePolicy
        name, args = s["pending_call"]
        tool = self.by_name.get(name)
        if tool is not None:
            tool.last_cost_usd = 0.0
        obs, status = self._loop._execute(name, args)                             # never raises (G2)
        cost = s.get("cost", 0.0) + (tool.last_cost_usd if tool is not None else 0.0)
        i = s.get("iters", 0)
        call_id = f"call_{i}"
        return {"steps": [{"tool": name, "args": args, "observation": obs, "status": status,
                           "ok": status == "ok"}],
                "history": [{"role": "assistant", "content": None,
                             "tool_calls": [{"id": call_id, "type": "function",
                                             "function": {"name": name, "arguments": json.dumps(args)}}]},
                            {"role": "tool", "tool_call_id": call_id, "content": obs}],
                "iters": i + 1, "cost": cost, "pending_call": None}

    def _step_limit(self, s: AgentState) -> dict:                                 # deterministic (G1)
        return {"answer": STEP_LIMIT_MSG, "stop_reason": "max_steps"}

    def _cost_limit(self, s: AgentState) -> dict:                                 # deterministic (G5)
        ok = [st for st in s.get("steps", []) if st["status"] == "ok"]
        head = (f"(stopped: this question reached the cost limit of ${self.cost_cap_usd:.4f} after "
                f"{len(s.get('steps', []))} tool call(s), so no further model call was made.)")
        if not ok:
            return {"answer": head + " Nothing usable was gathered; please ask a narrower question.",
                    "stop_reason": "cost_limit"}
        last = ok[-1]
        obs = last["observation"] if len(last["observation"]) <= 600 else last["observation"][:600] + " …"
        return {"answer": f"{head}\nPartial answer — the last result ({last['tool']}):\n{obs}",
                "stop_reason": "cost_limit"}

    @staticmethod
    def _finish(s: AgentState) -> dict:                                           # deterministic: cited-id guard
        answer, dropped = guard_citations(s.get("answer") or "", s.get("steps", []))
        if s.get("pii_redacted"):
            answer += ("\n\n(Personal data in your question was removed before any model call: "
                       f"{', '.join(s['pii_redacted'])}.)")
        return {"answer": answer, "dropped_citations": dropped}

    # ─── edges: deterministic routing ────────────────────────────────────────
    @staticmethod
    def _after_memory(s: AgentState) -> str:
        return "finish" if s.get("stop_reason") else "gate"

    def _gate(self, s: AgentState) -> str:
        if s.get("iters", 0) >= s["max_steps"]:
            return "step_limit"
        if s.get("cost", 0.0) >= self.cost_cap_usd:                              # before EVERY think, incl. the last
            return "cost_limit"
        return "think"

    @staticmethod
    def _after_think(s: AgentState) -> str:
        return "finish" if s.get("stop_reason") else "tool"

    def _build(self):
        g = StateGraph(AgentState)
        g.add_node("pii_check", self._pii_check)
        g.add_node("memory", self._memory)
        g.add_node("think", self._think)
        g.add_node("tool", self._tool)
        g.add_node("step_limit", self._step_limit)
        g.add_node("cost_limit", self._cost_limit)
        g.add_node("finish", self._finish)
        g.add_edge(START, "pii_check")
        g.add_edge("pii_check", "memory")
        gate_map = {"think": "think", "step_limit": "step_limit", "cost_limit": "cost_limit"}
        g.add_conditional_edges("memory", lambda s: self._gate(s) if self._after_memory(s) == "gate" else "finish",
                                {**gate_map, "finish": "finish"})
        g.add_conditional_edges("think", self._after_think, {"finish": "finish", "tool": "tool"})
        g.add_conditional_edges("tool", self._gate, gate_map)
        g.add_edge("step_limit", "finish")
        g.add_edge("cost_limit", "finish")
        g.add_edge("finish", END)
        return g.compile()

    def mermaid(self) -> str:
        return self.graph.get_graph().draw_mermaid()

    # ─── run: same signature and result as Agent.run ─────────────────────────
    def run(self, question: str, max_steps: int = MAX_STEPS, user_id: str | None = None) -> dict:
        t0 = time.perf_counter()
        init: AgentState = {"question": question, "user_id": user_id, "max_steps": max_steps, "steps": [],
                            "history": [], "iters": 0, "cost": 0.0, "prompt_tokens": 0, "context": "",
                            "memory_used": False, "memory_note": None, "answer": None, "stop_reason": None}
        try:
            # nodes per run ≤ 2 (pii, memory) + 2 per step + 2 (limit, finish); the limit is a backstop only
            s = self.graph.invoke(init, {"recursion_limit": 2 * max_steps + 8})
        except GraphRecursionError:                                               # never an empty answer (G1)
            s = {**init, "answer": STEP_LIMIT_MSG, "stop_reason": "max_steps", "dropped_citations": []}
        steps = s.get("steps", [])
        # "question" is the REDACTED text (identical to what was typed when no PII was found), so the API
        # response and its logs never echo the personal data back
        return {"question": s.get("question", question), "answer": s.get("answer") or "", "steps": steps,
                "tool_used": steps[-1]["tool"] if steps else None,
                "stopped": s.get("stop_reason") == "max_steps", "stop_reason": s.get("stop_reason"),
                "dropped_citations": s.get("dropped_citations", []),
                "memory_used": s.get("memory_used", False), "memory_note": s.get("memory_note"),
                "router": getattr(self.router, "name", type(self.router).__name__),
                "prompt_tokens": s.get("prompt_tokens", 0),
                "cost_usd": round(s.get("cost", 0.0), 6), "latency_s": round(time.perf_counter() - t0, 3),
                "graph_version": GRAPH_VERSION, "pii_redacted": s.get("pii_redacted", []),
                "pii_detector": s.get("pii_detector"), "cost_cap_usd": self.cost_cap_usd}


def build_graph_agent(index, settings, cost_cap_usd: float = COST_CAP_USD, pii_mode: str = "auto",
                      **kw) -> GraphAgent:
    """build_agent(...)'s arguments, returned as a GraphAgent over the same tools, router, policy and memory
    (build_agent(..., runtime="graph") does the same with the defaults; this one exposes the cap and PII mode)."""
    from src.agents.agent import build_agent
    a = build_agent(index, settings, runtime="loop", **kw)
    return GraphAgent(a.tools, a.router, policy=a.policy, memory=a.memory, today=a.today,
                      cost_cap_usd=cost_cap_usd, pii_mode=pii_mode)
