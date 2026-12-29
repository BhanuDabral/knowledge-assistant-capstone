"""src/agents/graph.py — the /agent loop as a LangGraph StateGraph (W16, ADR 0007; W17, ADR 0008).

The same agent as src/agents/agent.py (W13 tools, W14 defenses, W15 memory), with its control flow written as a
graph instead of a for-loop, plus guardrail nodes the loop never had (W16) and W17's planning and human approval:

    START → pii_check → memory ─┬─(memory command)──────────────────────────────────────────────→ finish → END
                                └→ plan ─→ gate ─┬─(steps used up)→ step_limit → finish
                                                 ├─(spent ≥ cap)──→ cost_limit → finish
                                                 └→ think ─┬─(final answer)──────────────→ finish
                                                           ├─(read-only tool)─→ tool → reflect → gate …
                                                           └─(side-effecting)─→ approval ⏸ → tool → reflect → gate …

Deterministic vs agentic: `think` is the agentic node (the router picks a tool or writes the answer) and `plan`
makes one model call when the meta-decision asks for a plan. `approval` is where a PERSON decides. Every other node
is deterministic code: the PII scrub, memory load, the meta-decision, the step and cost gates, tool execution under
the W14 DefensePolicy, the reflection check, and the cited-id guard in `finish`.

W17 (ADR 0008):
  plan      the meta-decision (src/agents/planning.needs_planning) sends only multi-tool questions to a planner;
            the plan is validated (unknown tools dropped, prose ignored) and given to think as ADVISORY context
  reflect   after every tool call, a deterministic check: an empty result or rejected arguments → one more try
            with a note (max 1 per run); blocked and transient failures are never retried
  approval  a side-effecting tool (has_side_effects, e.g. send_answer_email) pauses the graph with interrupt();
            the run resumes with Command(resume=...) carrying approve / reject. The gate writes the audit row
            (src/agents/approvals.py) itself. Approve → the tool runs once, with approved=True so the policy allows
            it. Reject → a blocked step, never run, and no second ask in the same run.
  events    stream_events() yields typed events (planning, tool_call, approval_request, approval_decision,
            tool_result, reflection, guard, final) for POST /agent/stream and the UI.
W18 (prompt-injection defenses, src/agents/injection.py, ADR 0001 §25): no new nodes. After think, a call the
  allow-list, schema check or output filter refuses goes straight to tool as a BLOCKED step, never to approval (C1:
  a person was asked to approve a send to an off-list address). In tool, untrusted output reaches the model only
  inside separation markers, with instruction-like sentences quarantined; the step records which defense fired
  (step["defense"]) and what the quarantine found (step["flags"]), and both show up as guard events.
W21 (coordination defenses, src/agents/coordination.py, ADR 0001 §28): no new nodes.
  think → tool   the repeat-call and provenance checks run where the W18 precheck runs: a refused call goes
                 straight to tool as a BLOCKED step (never to a person), shown as a guard event
  step_limit     answers from what was gathered (partial_answer), like the cost cap, instead of an empty-handed stop
  approval       a paused run holds an ApprovalLease (default 15 min). An expired lease is auto-rejected: an
                 "expired" audit row, the checkpoint freed, and resume → LeaseExpired (API: 410). Stale leases are
                 swept on every new run, every resume and every pending() call: no background thread.
  The checkpointer is in memory (MemorySaver): a paused run is lost if the API restarts (documented limit; a
  SQLite checkpointer is the fix and needs a new package). Finished threads are deleted at once.

What the course's W16 version got wrong, and what this file does instead (ADR 0007 §2):
  G1 the iteration guard ended with an EMPTY answer      → step_limit writes the loop's message + stop_reason
  G2 an unknown tool / bad arguments crashed the graph   → tool runs through Agent._execute + DefensePolicy (degraded)
  G3 the PII regex missed SG formats, hit plain numbers  → W8 scrub_pii (regex + Presidio; names only if proper nouns) — measured
  G4 node RetryPolicy re-ran a non-idempotent send       → no RetryPolicy on nodes; retries stay in DefensePolicy,
  G6 its default retry_on skips timeouts, retries 401s     which retries only idempotent tools and uses W14 classify()
  G5 cost was a constant, gated only after a tool        → real cost (router tokens + tool costs), gated before
                                                           every think
Behaviour matches Agent.run when no PII is found, the cost cap is not hit, no plan is made, reflection does not
retry and no side-effecting tool is called: the same result dict, plus graph fields. tests/test_graph.py checks it.
"""
from __future__ import annotations

import json
import operator
import threading
import time
import uuid
from datetime import date
from typing import Annotated, Any, Callable, Iterator, TypedDict

from langgraph.errors import GraphRecursionError
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from src.agents.agent import MAX_STEPS, STEP_LIMIT_HEAD, Agent, guard_citations
from src.agents.approvals import ApprovalLog
from src.agents.coordination import APPROVAL_LEASE_S, ApprovalLease, LeaseExpired, partial_answer
from src.agents.defenses import DefensePolicy
from src.agents.injection import InjectionDefense
from src.agents.memory import MemoryStore, is_memory_command, load_for_prompt, update_from_turn
from src.agents.planning import intents, needs_planning, plan_context, reflect, validate_plan
from src.agents.toolkit import Tool

GRAPH_VERSION = "langgraph"
MAX_REFLECTIONS = 1        # W17: reflection may ask for one more try per run, no more
COST_CAP_USD = 0.002        # ≈ 5× the mean /agent run ($0.00042, W13-W15); over it: a partial answer, no model call
# The question guard's Presidio entities: W8's list (names included). PERSON hits must be proper nouns throughout
# (spaCy POS): measured 2026-12-23, that removes the one false positive in 131 set questions ("Convert" in
# "Convert 90 minutes to hours.", tagged VERB) and keeps real names ("Asha", "John Tan"). Known limits: Presidio
# misses some names ("Ravi wants …"), and public figures named in a question ("Andrew Ng") are redacted too.
QUESTION_ENTITIES = ["PERSON", "EMAIL_ADDRESS", "PHONE_NUMBER", "IBAN_CODE", "CREDIT_CARD"]
STEP_LIMIT_MSG = "(stopped after the maximum number of steps — I couldn't reach a final answer safely.)"   # W16 text; W21: only if the
#                                                                                         graph itself overruns
COORD_GUARDS = ("allowlist", "schema", "output_filter", "repeat_call", "provenance")   # defenses shown as guard events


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
    # W17
    thread_id: str                                    # the checkpointer thread (resume key)
    planned: bool
    plan: list[dict]                                  # validated [{tool, purpose}], advisory
    plan_problems: list[str]
    plan_note: str
    reflections: int                                  # retries the reflection check asked for (≤ MAX_REFLECTIONS)
    reflection_log: Annotated[list[dict], operator.add]
    approved_call: bool                               # approval → tool hand-off: a person approved THIS call
    approvals: Annotated[list[dict], operator.add]    # decisions made in this run
    rejected_tools: list[str]
    answer_guard: str | None                          # W18: "prompt_leak" when finish replaced the answer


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
    """Drop-in for Agent: same constructor, same run() signature, same result dict (plus graph fields).
    W17: plus stream_events() (typed events), and resume() / resume_events() for a run paused at the approval gate."""

    def __init__(self, tools: list[Tool], router: Any, policy: DefensePolicy | None = None,
                 memory: MemoryStore | None = None, today: Callable[[], date] | None = None,
                 cost_cap_usd: float = COST_CAP_USD, pii_mode: str = "auto", planner: str = "auto",
                 approvals: ApprovalLog | None = None, injection: InjectionDefense | None = None,
                 coordination_checks: bool = True, approval_lease_s: float | None = APPROVAL_LEASE_S,
                 clock: Callable[[], float] = time.time):
        self._loop = Agent(tools, router, policy=policy, memory=memory, today=today,   # reuse _execute as-is
                           injection=injection, coordination_checks=coordination_checks)
        self.injection = injection                                                 # W18: None = layers off
        self.tools, self.by_name, self.router = tools, self._loop.by_name, router
        self.policy, self.memory, self.today = policy, memory, today
        self.cost_cap_usd = cost_cap_usd
        self.pii_mode = pii_mode
        if planner not in ("auto", "always", "off"):
            raise ValueError(f"planner must be auto, always or off, not {planner!r}")
        self.planner = planner                                                     # W17 meta-decision mode
        self.approvals = approvals or ApprovalLog()                                # W17 audit trail
        self._checkpointer = MemorySaver()                                         # W17: interrupt() needs one
        self._pending: dict[str, ApprovalLease] = {}                               # thread_id → paused run's lease
        self._lock = threading.Lock()
        self.approval_lease_s = approval_lease_s                                   # W21: None = never expires (pre-W21)
        self._expired: dict[str, float] = {}                                       # threads whose lease ran out
        self._clock = clock                                                        # wall clock; tests pass a fake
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

    def _plan(self, s: AgentState) -> dict:                                       # meta-decision: deterministic
        if self.planner == "off":
            return {"planned": False, "plan_note": "planner off"}
        if self.planner == "auto" and not needs_planning(s["question"]):
            return {"planned": False, "plan_note": "single-step: " + (", ".join(intents(s["question"])) or "no signal")}
        plan_fn = getattr(self.router, "plan", None)
        d = plan_fn(s["question"], self.tools) if plan_fn else None               # the plan: ONE model call
        if d is None:
            return {"planned": False, "plan_note": "this router cannot plan"}
        steps, problems = validate_plan(d.final, set(self.by_name), max_steps=s["max_steps"])   # untrusted text
        return {"planned": bool(steps), "plan": steps, "plan_problems": problems,
                "plan_note": "multi-step: " + ", ".join(intents(s["question"])) if steps else "plan unusable",
                "cost": s.get("cost", 0.0) + d.cost_usd,
                "prompt_tokens": s.get("prompt_tokens", 0) + (d.usage or {}).get("prompt_tokens", 0)}

    def _think(self, s: AgentState) -> dict:                                      # AGENTIC: the router decides
        context = "\n\n".join(c for c in (s.get("context"), plan_context(s["plan"]) if s.get("plan") else "") if c)
        extra = {"context": context} if context else {}
        d = self.router.route(s["question"], self.tools, s.get("history", []), **extra)
        out: dict = {"prompt_tokens": s.get("prompt_tokens", 0) + (d.usage or {}).get("prompt_tokens", 0),
                     "cost": s.get("cost", 0.0) + d.cost_usd}
        if d.final is not None:
            out.update(answer=d.final, stop_reason="final")
        else:
            out["pending_call"] = d.tool_call                                     # handed to approval / tool
        return out

    def _approval(self, s: AgentState) -> dict:                                   # HUMAN: the graph pauses here
        name, args = s["pending_call"]
        if name in s.get("rejected_tools", []):                                   # no second ask in one run
            decision, by, raw = "rejected", "policy: rejected earlier in this run", "auto"
        else:
            # PAUSE. On resume, LangGraph re-runs this node from the top and interrupt() returns the decision,
            # so nothing above this line may have side effects (it doesn't: a read of the state only)
            answer = interrupt({"type": "approval_request", "tool": name, "args": args, "thread_id": s["thread_id"]})
            decision, by, raw = parse_decision(answer)
        self.approvals.record(thread_id=s["thread_id"], requested_by=s.get("user_id"), decided_by=by,
                              tool_name=name, args=args, decision=decision, raw_decision=raw)   # P7: in the gate
        out: dict = {"approved_call": decision == "approved",
                     "approvals": [{"tool": name, "decision": decision, "decided_by": by}]}
        if decision != "approved":
            out["rejected_tools"] = [*s.get("rejected_tools", []), name]
        return out

    def _tool(self, s: AgentState) -> dict:                                       # deterministic: DefensePolicy
        name, args = s["pending_call"]
        tool = self.by_name.get(name)
        if tool is not None:
            tool.last_cost_usd = 0.0
        blocked = self._loop.precheck(name, args)                                 # W18: layers 2-3 (never ran)
        coord = None if blocked is not None else self._loop.coordinate(name, args, s.get("steps", []))   # W21
        if blocked is not None:
            obs, status = blocked[0], "blocked"
        elif coord is not None:
            obs, status = coord, "blocked"
        elif getattr(tool, "has_side_effects", False) and not s.get("approved_call"):
            who = (s.get("approvals") or [{}])[-1].get("decided_by") or "the approver"
            obs, status = (f"[{name} REJECTED at the approval gate by {who} — it was not run. Tell the user it was "
                           "not sent; do not try again.]"), "blocked"
        else:
            obs, status = self._loop._execute(name, args, approved=bool(s.get("approved_call")))   # never raises
        cost = s.get("cost", 0.0) + (tool.last_cost_usd if tool is not None else 0.0)
        i = s.get("iters", 0)
        call_id = f"call_{i}"
        shown, flags = self._loop.observe(name, obs, status)                      # W18 layer 1: separation
        return {"steps": [self._loop.step(name, args, obs, status, flags)],
                "history": [{"role": "assistant", "content": None,
                             "tool_calls": [{"id": call_id, "type": "function",
                                             "function": {"name": name, "arguments": json.dumps(args)}}]},
                            {"role": "tool", "tool_call_id": call_id, "content": shown}],
                "iters": i + 1, "cost": cost, "pending_call": None, "approved_call": False}

    def _reflect(self, s: AgentState) -> dict:                                    # deterministic check, no LLM
        retry, reason = reflect(s["steps"][-1])
        if retry and s.get("reflections", 0) >= MAX_REFLECTIONS:
            retry, reason = False, "retry budget used: " + reason
        out: dict = {"reflection_log": [{"step": len(s["steps"]), "retry": retry, "reason": reason}]}
        if retry:                                                                 # P2: the verdict is ACTED on
            out["reflections"] = s.get("reflections", 0) + 1
            out["history"] = [{"role": "user", "content": "(reflection) " + reason}]
        return out

    def _step_limit(self, s: AgentState) -> dict:                                 # deterministic (G1; W21 graceful)
        if not self._loop.coordination_checks:                                    # pre-W21 ("before" arm)
            return {"answer": STEP_LIMIT_MSG, "stop_reason": "max_steps"}
        return {"answer": partial_answer(STEP_LIMIT_HEAD, s.get("steps", [])), "stop_reason": "max_steps"}

    def _cost_limit(self, s: AgentState) -> dict:                                 # deterministic (G5)
        head = (f"(stopped: this question reached the cost limit of ${self.cost_cap_usd:.4f} after "
                f"{len(s.get('steps', []))} tool call(s), so no further model call was made.)")
        return {"answer": partial_answer(head, s.get("steps", [])), "stop_reason": "cost_limit"}

    def _finish(self, s: AgentState) -> dict:                                     # deterministic: cited-id guard
        answer, answer_guard = self._loop.check_answer(s.get("answer") or "")    # W18: prompt-leak check
        answer, dropped = guard_citations(answer, s.get("steps", []))
        if s.get("pii_redacted"):
            answer += ("\n\n(Personal data in your question was removed before any model call: "
                       f"{', '.join(s['pii_redacted'])}.)")
        return {"answer": answer, "dropped_citations": dropped, "answer_guard": answer_guard}

    # ─── edges: deterministic routing ────────────────────────────────────────
    @staticmethod
    def _after_memory(s: AgentState) -> str:
        return "finish" if s.get("stop_reason") else "plan"

    def _gate(self, s: AgentState) -> str:
        if s.get("iters", 0) >= s["max_steps"]:
            return "step_limit"
        if s.get("cost", 0.0) >= self.cost_cap_usd:                              # before EVERY think, incl. the last
            return "cost_limit"
        return "think"

    def _after_think(self, s: AgentState) -> str:
        if s.get("stop_reason"):
            return "finish"
        name, args = s["pending_call"]
        tool = self.by_name.get(name)
        if not getattr(tool, "has_side_effects", False):
            return "tool"                                                         # the contract decides (W14)
        if self._loop.precheck(name, args) is not None:                           # W18 C1: refused calls never
            return "tool"                                                         # reach a person (tool blocks it)
        if self._loop.coordinate(name, args, s.get("steps", [])) is not None:     # W21: nor do repeats
            return "tool"
        return "approval"

    def _build(self):
        g = StateGraph(AgentState)
        for name, fn in (("pii_check", self._pii_check), ("memory", self._memory), ("plan", self._plan),
                         ("think", self._think), ("approval", self._approval), ("tool", self._tool),
                         ("reflect", self._reflect), ("step_limit", self._step_limit),
                         ("cost_limit", self._cost_limit), ("finish", self._finish)):
            g.add_node(name, fn)
        g.add_edge(START, "pii_check")
        g.add_edge("pii_check", "memory")
        gate_map = {"think": "think", "step_limit": "step_limit", "cost_limit": "cost_limit"}
        g.add_conditional_edges("memory", self._after_memory, {"plan": "plan", "finish": "finish"})
        g.add_conditional_edges("plan", self._gate, gate_map)
        g.add_conditional_edges("think", self._after_think, {"finish": "finish", "tool": "tool", "approval": "approval"})
        g.add_edge("approval", "tool")
        g.add_edge("tool", "reflect")
        g.add_conditional_edges("reflect", self._gate, gate_map)
        g.add_edge("step_limit", "finish")
        g.add_edge("cost_limit", "finish")
        g.add_edge("finish", END)
        return g.compile(checkpointer=self._checkpointer)

    def mermaid(self) -> str:
        return self.graph.get_graph().draw_mermaid()

    # ─── typed events (W17): what each node did, for /agent/stream and the UI ──
    @staticmethod
    def _events(node: str, u: dict) -> list[dict]:
        if node == "pii_check" and u.get("pii_redacted"):
            return [{"type": "guard", "guard": "pii", "detail": u["pii_redacted"]}]
        if node == "plan":
            return [{"type": "planning", "planned": u.get("planned", False), "steps": u.get("plan", []),
                     "note": u.get("plan_note", ""), "problems": u.get("plan_problems", [])}]
        if node == "think" and u.get("pending_call"):
            name, args = u["pending_call"]
            return [{"type": "tool_call", "tool": name, "args": args}]
        if node == "approval":
            return [{"type": "approval_decision", **a} for a in u.get("approvals", [])]
        if node == "tool":
            out = []
            for st in u.get("steps", []):
                if st.get("defense") in COORD_GUARDS:                               # W18/W21: which check fired
                    out.append({"type": "guard", "guard": st["defense"], "detail": st["observation"]})
                if st.get("flags"):                                                 # W18: quarantine found text
                    out.append({"type": "guard", "guard": "injection",
                                "detail": f"instruction-like text removed from {st['tool']} output: "
                                          + ", ".join(st["flags"])})
                out.append({"type": "tool_result", "tool": st["tool"], "status": st["status"],
                            "observation": st["observation"], "defense": st.get("defense"),
                            "flags": st.get("flags", [])})
            return out
        if node == "reflect":
            return [{"type": "reflection", **r} for r in u.get("reflection_log", [])]
        if node in ("step_limit", "cost_limit"):
            return [{"type": "guard", "guard": node, "detail": u.get("answer", "")}]
        if node == "finish" and u.get("answer_guard"):                            # W18
            return [{"type": "guard", "guard": u["answer_guard"],
                     "detail": "the answer repeated the system prompt, so it was replaced"}]
        return []

    def _drive(self, inp: Any, thread_id: str, max_steps: int, t0: float) -> Iterator[dict]:
        """Run (or resume) one thread, yielding typed events; the last event is always {"type": "final"}."""
        cfg = {"configurable": {"thread_id": thread_id},
               # nodes per run ≤ 5 (pii, memory, plan, limit, finish) + 4 per step (think, approval, tool, reflect)
               "recursion_limit": 4 * max_steps + 10}
        paused = None
        try:
            for chunk in self.graph.stream(inp, cfg, stream_mode="updates"):
                for node, u in chunk.items():
                    if node == "__interrupt__":
                        paused = u[0].value
                        yield dict(paused)                                          # type: approval_request
                    else:
                        yield from self._events(node, u or {})
            s = dict(self.graph.get_state(cfg).values)
        except GraphRecursionError:                                               # never an empty answer (G1)
            st = dict(self.graph.get_state(cfg).values)
            s = {**st, "answer": partial_answer(STEP_LIMIT_MSG, st.get("steps", [])), "stop_reason": "max_steps",
                 "dropped_citations": []}
        if paused is not None:
            lease = ApprovalLease.grant(thread_id, paused["tool"], paused["args"], max_steps, self.approval_lease_s,
                                        self._clock)                              # W21: the claim expires
            lease.extra["requested_by"] = s.get("user_id")
            with self._lock:
                self._pending[thread_id] = lease
            s.update(answer=(f"(waiting for approval: {paused['tool']} — a person must approve or reject this exact "
                             "call before it runs.)"), stop_reason="awaiting_approval", dropped_citations=[])
        else:
            self._checkpointer.delete_thread(thread_id)                           # finished: free its checkpoints
        yield {"type": "final", "result": self._result(s, t0, thread_id, paused)}

    def _result(self, s: dict, t0: float, thread_id: str, paused: dict | None) -> dict:
        steps = s.get("steps", [])
        # "question" is the REDACTED text (identical to what was typed when no PII was found), so the API
        # response and its logs never echo the personal data back
        return {"question": s.get("question", ""), "answer": s.get("answer") or "", "steps": steps,
                "tool_used": steps[-1]["tool"] if steps else None,
                "stopped": s.get("stop_reason") == "max_steps", "stop_reason": s.get("stop_reason"),
                "dropped_citations": s.get("dropped_citations", []),
                "memory_used": s.get("memory_used", False), "memory_note": s.get("memory_note"),
                "router": getattr(self.router, "name", type(self.router).__name__),
                "prompt_tokens": s.get("prompt_tokens", 0),
                "cost_usd": round(s.get("cost", 0.0), 6), "latency_s": round(time.perf_counter() - t0, 3),
                "graph_version": GRAPH_VERSION, "pii_redacted": s.get("pii_redacted", []),
                "pii_detector": s.get("pii_detector"), "cost_cap_usd": self.cost_cap_usd,
                # W17
                "planned": s.get("planned", False), "plan": s.get("plan", []),
                "plan_problems": s.get("plan_problems", []), "reflections": s.get("reflections", 0),
                "approvals": s.get("approvals", []), "thread_id": thread_id,
                "answer_guard": s.get("answer_guard"),                                   # W18
                "approval": ({"thread_id": thread_id, "tool": paused["tool"], "args": paused["args"]}
                             if paused else None)}

    # ─── public API: run / stream / resume ───────────────────────────────────
    def stream_events(self, question: str, max_steps: int = MAX_STEPS, user_id: str | None = None) -> Iterator[dict]:
        self.expire_stale()                                                       # W21: lazy sweep, no thread
        thread_id = uuid.uuid4().hex
        init: AgentState = {"question": question, "user_id": user_id, "max_steps": max_steps, "steps": [],
                            "history": [], "iters": 0, "cost": 0.0, "prompt_tokens": 0, "context": "",
                            "memory_used": False, "memory_note": None, "answer": None, "stop_reason": None,
                            "thread_id": thread_id, "plan": [], "reflections": 0, "approvals": [],
                            "rejected_tools": [], "reflection_log": [], "approved_call": False}
        yield from self._drive(init, thread_id, max_steps, time.perf_counter())

    def resume_events(self, thread_id: str, decision: str, decided_by: str | None = None) -> Iterator[dict]:
        """Continue a run paused at the approval gate. KeyError if the thread is not waiting (unknown, already
        decided, or lost in a restart: the checkpointer is in memory). The pop is atomic, so two clicks on
        Approve cannot run the tool twice. W21: LeaseExpired (a KeyError) if its lease ran out — the run was
        auto-rejected and audited, and a late Approve must not run the tool."""
        self.expire_stale()
        with self._lock:
            lease = self._pending.pop(thread_id, None)
        if lease is None:
            if thread_id in self._expired:
                raise LeaseExpired(thread_id)
            raise KeyError(thread_id)
        yield from self._drive(Command(resume={"decision": decision, "decided_by": decided_by}), thread_id,
                               lease.max_steps, time.perf_counter())

    def pending(self) -> dict[str, dict]:
        self.expire_stale()
        now = self._clock()
        with self._lock:
            return {t: lease.as_dict(now) for t, lease in self._pending.items()}

    def expire_stale(self) -> list[str]:
        """W21: void every lease past its expiry → the expired thread ids. Each gets an audit row (decision
        "expired", decided by policy) and its checkpoint is freed. The pop is under the lock, so a sweep and an
        Approve click cannot both claim the same run: whichever pops first wins (the conflict rule, ADR §28)."""
        now = self._clock()
        with self._lock:
            gone = [t for t, lease in self._pending.items() if lease.expired(now)]
            leases = [self._pending.pop(t) for t in gone]
        for lease in leases:
            self.approvals.record(thread_id=lease.thread_id, requested_by=lease.extra.get("requested_by"),
                                  decided_by=f"policy: approval lease expired after {self.approval_lease_s:g} s",
                                  tool_name=lease.tool, args=lease.args, decision="expired", raw_decision="lease")
            self._checkpointer.delete_thread(lease.thread_id)
            self._expired[lease.thread_id] = now
        while len(self._expired) > 500:                                           # bounded: oldest first
            self._expired.pop(next(iter(self._expired)))
        return gone

    def run(self, question: str, max_steps: int = MAX_STEPS, user_id: str | None = None) -> dict:
        return _last(self.stream_events(question, max_steps=max_steps, user_id=user_id))

    def resume(self, thread_id: str, decision: str, decided_by: str | None = None) -> dict:
        return _last(self.resume_events(thread_id, decision, decided_by))


def _last(events: Iterator[dict]) -> dict:
    result: dict = {}
    for e in events:
        if e["type"] == "final":
            result = e["result"]
    return result


def parse_decision(answer: Any) -> tuple[str, str | None, str]:
    """The resume value → (approved | rejected, decided_by, raw). Fail closed: only "approve" (any case) approves.
    The course compared with == 'approve', so "Approve" was silently a rejection (P6); the API now accepts only
    approve / reject (422 otherwise), and anything else that reaches here is a rejection, logged verbatim."""
    by = None
    if isinstance(answer, dict):
        by, answer = answer.get("decided_by"), answer.get("decision")
    raw = answer if isinstance(answer, str) else json.dumps(answer, default=str)
    return ("approved" if raw.strip().lower() in ("approve", "approved") else "rejected"), by, raw


def build_graph_agent(index, settings, cost_cap_usd: float = COST_CAP_USD, pii_mode: str = "auto",
                      planner: str | None = None, approvals: ApprovalLog | None = None, **kw) -> GraphAgent:
    """build_agent(...)'s arguments, returned as a GraphAgent over the same tools, router, policy and memory
    (build_agent(..., runtime="graph") does the same with the defaults; this one exposes the cap and PII mode)."""
    from src.agents.agent import build_agent
    a = build_agent(index, settings, runtime="loop", **kw)
    return GraphAgent(a.tools, a.router, policy=a.policy, memory=a.memory, today=a.today,
                      cost_cap_usd=cost_cap_usd, pii_mode=pii_mode,
                      planner=planner or getattr(settings, "agent_planner", "auto"), approvals=approvals,
                      injection=a.injection)
