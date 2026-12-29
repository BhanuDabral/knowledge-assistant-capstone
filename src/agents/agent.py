"""src/agents/agent.py — the agent loop (W13; hardened in W14).

The whole of "an agent" is this loop (ReAct: reason → act → observe → repeat):

    decide (which tool?) → call it → observe the result → decide again → answer

The intelligence is in the router (which tool) and the tools (what they do); the loop runs the cycle until the
router produces a final answer or the step budget runs out. Built by hand, no framework (LangGraph: W16).

W13: cost and latency per run (router tokens + tool costs, so KPIs 6 and 7 cover the agent too), the router's name
in the result, and default_tools() built around the app's own index and settings.

W14 (failure-oriented design, ADR 0005): every tool call goes through a DefensePolicy (permissioning, circuit
breaker, retry for idempotent tools, fast-fail), so a failing tool degrades the answer instead of crashing the
run; each step carries a status (ok · degraded · blocked); the step budget (`max_steps`, the course's max_iter
guard) stops a runaway loop; and a cited-id guard removes any chunk id the final answer cites that no
search_documents step returned (the silent-failure defense /ask has had since W6).

W18 (prompt-injection defenses, src/agents/injection.py, ADR 0001 §25): before a call runs, the allow-list and the
output filter (layers 2 and 3) can block it; after it runs, untrusted output (corpus passages, web results) reaches
the model only inside separation markers with instruction-like sentences quarantined (layer 1). The step keeps the
raw observation (the cited-id guard reads it) and records which defense fired and what the quarantine found.

W21 (coordination defenses, src/agents/coordination.py, ADR 0001 §28): before a call runs, the repeat-call check
(an identical call already ran in this run) and the provenance check (get_passage_context only reads a chunk id a
search returned in this run) can block it; the step limit now answers from what was gathered (partial_answer).
`coordination_checks=False` restores the pre-W21 behaviour (both checks off, the old step-limit message): the
drill's "before" arm.

W15 (memory, ADR 0006): an optional MemoryStore of allowlisted user preferences (answer format only,
after the measurement). For a run given a user_id, the stored preferences are added to the system prompt as fixed template text
(never the user's own words), "remember …" / "forget …" turns update the store without a model call, and the
result reports memory_used, memory_note and prompt_tokens. No store or no user_id → the W14 behaviour exactly.
"""
from __future__ import annotations

import json
import re
import time
from datetime import date
from pathlib import Path
from typing import Any, Callable

from src.agents import coordination
from src.agents.defenses import DefensePolicy, PermanentError, TransientError
from src.agents.injection import InjectionDefense, defense_of
from src.agents.memory import MemoryStore, is_memory_command, load_for_prompt, update_from_turn
from src.agents.router import Decision, LLMRouter, StubRouter
from src.agents.toolkit import CalculateTool, QuerySqlTool, SearchDocumentsTool, SearchWebTool, SendAnswerEmailTool, Tool
from src.agents.toolkit.query_sql import DB_PATH
from src.agents.toolkit.send_answer_email import OUTBOX_DB
from src.pipeline.settings import Settings

MAX_STEPS = 4
STEP_LIMIT_HEAD = "(stopped after the maximum number of steps, before a final answer.)"     # W21: + partial answer
STEP_LIMIT_MSG_W16 = "(stopped after the maximum number of steps — I couldn't reach a final answer safely.)"   # pre-W21
# a chunk id anywhere in the answer, e.g. [veritas-document-3a:p12:c40] or "chunk ids: a:p1:c2, b:p3:c4" — the shape
# is distinctive enough to match bare (w14-live-1 found gpt-4o-mini writing a list, which a one-id-per-bracket
# pattern missed)
_CHUNK_ID = re.compile(r"(?<![\w.-])([a-z0-9][a-z0-9._-]*:p\d+:c\d+)(?!\w)")
_EMPTIED = re.compile(r"\s*[\[(][A-Za-z :]*(?:[:\s]|(?<=[\[(]))[\])]")            # "[source: chunk ids: ]", "(see )"
_RETRIEVED = re.compile(r"^\[([^\]]+)\] ", re.M)                          # search_documents output lines
CITABLE_TOOLS = ("search_documents", "get_passage_context")              # W20: both return "[chunk-id] …" lines


def default_tools(index, settings: Settings, offline_web: bool | None = None,
                  db_path: Path | str = DB_PATH, outbox_db: Path | str = OUTBOX_DB, tool_set: str | None = None,
                  escalations_db: Path | str | None = None) -> list[Tool]:
    """The four read-only tools: our corpus, its metadata (structured data), compute, and the web (external API);
    plus W17's send_answer_email (side-effecting: approval-gated on the graph runtime, always blocked on the loop).
    W20: tool_set "better" adds get_passage_context and escalate_to_human (src/agents/better_tools.py);
    None = settings.agent_tools (PIPELINE_AGENT_TOOLS), so the API and the eval scripts switch together."""
    tools: list[Tool] = [SearchDocumentsTool(index, settings), QuerySqlTool(db_path), CalculateTool(),
                         SearchWebTool(offline=offline_web), SendAnswerEmailTool(outbox_db)]
    if (tool_set or getattr(settings, "agent_tools", "base")) == "better":
        from src.agents.better_tools import ESCALATIONS_DB, better_tools
        tools += better_tools(index, db_path, escalations_db or ESCALATIONS_DB)
    return tools


def guard_citations(answer: str, steps: list[dict]) -> tuple[str, list[str]]:
    """Silent-failure defense: drop chunk ids the answer cites that no successful search_documents (or, W20,
    get_passage_context) step returned."""
    retrieved = {cid for s in steps if s["tool"] in CITABLE_TOOLS and s["status"] == "ok"
                 for cid in _RETRIEVED.findall(s["observation"])}
    dropped = list(dict.fromkeys(c for c in _CHUNK_ID.findall(answer) if c not in retrieved))
    if not dropped:
        return answer, []
    for c in dropped:
        e = re.escape(c)
        for pat in (rf"\s*\[{e}\]", rf"{e}\s*,\s*", rf"\s*,\s*{e}", e):    # [id] · first in a list · later · bare
            answer = re.sub(pat, "", answer)
    answer = _EMPTIED.sub("", answer)
    answer = re.sub(r"[ \t]+([.,;:])", r"\1", re.sub(r"[ \t]{2,}", " ", answer)).strip()
    what = "a citation to a passage that was" if len(dropped) == 1 else f"{len(dropped)} citations to passages that were"
    return answer + f"\n\n(Removed {what} not retrieved: {', '.join(dropped)}.)", dropped


class Agent:
    def __init__(self, tools: list[Tool], router: Any, policy: DefensePolicy | None = None,
                 memory: MemoryStore | None = None, today: Callable[[], date] | None = None,
                 injection: InjectionDefense | None = None, coordination_checks: bool = True):
        self.tools = tools
        self.by_name = {t.name: t for t in tools}
        self.router = router
        self.policy = policy                  # None = the bare loop (tests, and the W14 "before" demo)
        self.memory = memory                  # W15: a MemoryStore, or None = memory OFF (the default)
        self.today = today                    # injectable clock for TTL (tests, the eval)
        self.injection = injection            # W18: the three layers, or None = off (W13-W17 behaviour, the red-team's "off" arm)
        self.coordination_checks = coordination_checks   # W21: repeat-call + provenance checks (False = the drill's "before")

    def coordinate(self, name: str, args: dict, steps: list[dict]) -> str | None:
        """W21: the repeat-call and provenance checks for one call, given this run's steps so far → the blocked
        observation, or None. The graph asks this before the approval gate too, like precheck."""
        if not self.coordination_checks:
            return None
        return coordination.check(name, args or {}, steps)

    def precheck(self, name: str, args: dict) -> tuple[str, str] | None:
        """W18 layers 2-3 for one call → (observation, layer) if it must not run. The graph asks this BEFORE the
        approval gate, so a person is never shown an off-list or exfiltrating call."""
        tool = self.by_name.get(name)
        if tool is None or self.injection is None:
            return None
        return self.injection.precheck(tool, args or {})

    def observe(self, name: str, obs: str, status: str) -> tuple[str, list[str]]:
        """W18 layer 1: what the model is shown for a step → (history text, quarantine flags)."""
        tool = self.by_name.get(name)
        if tool is None or self.injection is None or status != "ok":
            return obs, []
        return self.injection.wrap(tool, obs)

    def check_answer(self, answer: str) -> tuple[str, str | None]:
        """W18 layer 3 on the final answer: replace one that repeats the router's system prompt."""
        if self.injection is None:
            return answer, None
        return self.injection.check_answer(answer, getattr(self.router, "system", "") or "")

    def step(self, name: str, args: dict, obs: str, status: str, flags: list[str]) -> dict:
        return {"tool": name, "args": args, "observation": obs, "status": status, "ok": status == "ok",
                "defense": defense_of(obs, status), "flags": flags}

    def _execute(self, name: str, args: dict, approved: bool = False) -> tuple[str, str]:
        """Run one tool call → (observation, status ∈ {ok, degraded, blocked}). Never raises.
        approved (W17): only the graph's approval node passes True; this loop never does, so here a side-effecting
        tool is always blocked."""
        tool = self.by_name.get(name)
        if tool is None:
            return f"[unknown tool '{name}' — use one of: {', '.join(self.by_name)}]", "degraded"
        blocked = self.precheck(name, args)                       # W18: allow-list, schema (side effects), output filter
        if blocked is not None:
            return blocked[0], "blocked"

        def call() -> str:
            try:
                return tool.call(args or {})
            except (TransientError, PermanentError, TimeoutError, ConnectionError):
                raise                                     # already typed: the policy retries or fast-fails
            except Exception as e:                        # bad / hallucinated arguments, bad schema = permanent
                raise PermanentError(" ".join(str(e).split())) from e

        if self.policy is not None:
            obs, status = self.policy.guard(tool, call, approved=approved)
        elif getattr(tool, "has_side_effects", False) and not approved:   # W17: unhardened still never acts unasked
            return f"[{name} BLOCKED — a side-effecting action needs human confirmation; it was not run]", "blocked"
        else:                                             # bare loop: a failure is reported, not survived
            try:
                obs, status = call(), "ok"
            except Exception as e:  # noqa: BLE001
                obs, status = f"{name} error: {e}", "degraded"
        if status == "ok":                                # errors a tool reports as text (the course's way)
            if obs.startswith(f"{name} DENIED"):
                status = "blocked"                        # the SQL rails refused it
            elif obs.startswith(f"{name} error"):
                status = "degraded"
        return obs, status

    def run(self, question: str, max_steps: int = MAX_STEPS, user_id: str | None = None) -> dict:
        t0 = time.perf_counter()
        history: list[dict] = []          # OpenAI-style assistant/tool turns
        steps: list[dict] = []
        cost = 0.0
        prompt_tokens = 0
        context, memory_used, memory_note = "", False, None

        def result(answer: str, stop_reason: str) -> dict:
            answer, answer_guard = self.check_answer(answer)                 # W18: prompt-leak check
            answer, dropped = guard_citations(answer, steps)
            return {"question": question, "answer": answer, "steps": steps,
                    "tool_used": steps[-1]["tool"] if steps else None,
                    "stopped": stop_reason == "max_steps", "stop_reason": stop_reason,
                    "dropped_citations": dropped, "answer_guard": answer_guard,
                    "memory_used": memory_used, "memory_note": memory_note,
                    "router": getattr(self.router, "name", type(self.router).__name__),
                    "prompt_tokens": prompt_tokens,
                    "cost_usd": round(cost, 6), "latency_s": round(time.perf_counter() - t0, 3)}

        # W15: long-term memory (only with a store AND a user): load → TTL → inject; 'remember'/'forget' is
        # handled here, without a model call, so a memory command never reaches the router or a tool
        if self.memory is not None and user_id:
            clock = {"today": self.today} if self.today else {}
            state, context = load_for_prompt(self.memory, user_id, **clock)
            memory_used = bool(context)
            if is_memory_command(question):
                memory_note = update_from_turn(self.memory, state, question, **clock)
                return result(memory_note or "", "final")

        for i in range(max_steps):
            extra = {"context": context} if context else {}     # W13-style routers keep working without memory
            decision: Decision = self.router.route(question, self.tools, history, **extra)
            prompt_tokens += (decision.usage or {}).get("prompt_tokens", 0)
            cost += decision.cost_usd
            if decision.final is not None:
                return result(decision.final, "final")
            name, args = decision.tool_call
            tool = self.by_name.get(name)
            if tool is not None:
                tool.last_cost_usd = 0.0
            coord = self.coordinate(name, args, steps)                # W21: repeat-call + provenance
            obs, status = (coord, "blocked") if coord is not None else self._execute(name, args)
            if tool is not None:
                cost += tool.last_cost_usd
            shown, flags = self.observe(name, obs, status)        # W18: separation + quarantine
            steps.append(self.step(name, args, obs, status, flags))
            call_id = f"call_{i}"
            history.append({"role": "assistant", "content": None,
                            "tool_calls": [{"id": call_id, "type": "function",
                                            "function": {"name": name, "arguments": json.dumps(args)}}]})
            history.append({"role": "tool", "tool_call_id": call_id, "content": shown})
        # the step-budget guard (the course's max_iter): non-negotiable, one bad model response can loop forever.
        # W21: a graceful stop — the last usable result as a partial answer, not an empty-handed message
        if not self.coordination_checks:                          # pre-W21 (the drill's "before" arm)
            return result(STEP_LIMIT_MSG_W16, "max_steps")
        return result(coordination.partial_answer(STEP_LIMIT_HEAD, steps), "max_steps")


def build_agent(index, settings: Settings, use_llm: bool | None = None, offline_web: bool | None = None,
                db_path: Path | str = DB_PATH, client=None, hardened: bool = True,
                policy: DefensePolicy | None = None, memory: MemoryStore | None = None,
                runtime: str | None = None, outbox_db: Path | str = OUTBOX_DB, approvals=None,
                planner: str | None = None, injection: InjectionDefense | None = None,
                tool_set: str | None = None, escalations_db: Path | str | None = None) -> Agent:
    """The 4-tool agent, hardened by default. use_llm defaults to the real router unless the app runs on the fake
    LLM (tests). memory (W15) is off unless a MemoryStore is passed; it is used only for runs given a user_id.
    runtime (W16): "loop" (this file) or "graph" (src/agents/graph.py, same parts + PII and cost guardrails);
    None = settings.agent_runtime (PIPELINE_AGENT_RUNTIME), so the API and the eval scripts switch together.
    W17 (graph only): planner auto | always | off (None = settings.agent_planner), approvals = the audit log
    (None = data/approval_log.db); outbox_db = where send_answer_email queues its demo messages.
    W18: injection = the three prompt-injection layers; None = all on (the shipped default). Pass
    injection.OFF (or a partial InjectionDefense) only to measure what each layer stops.
    W20: tool_set base | better (None = settings.agent_tools); escalations_db = where escalate_to_human opens tickets."""
    tools = default_tools(index, settings, offline_web=offline_web, db_path=db_path, outbox_db=outbox_db,
                          tool_set=tool_set, escalations_db=escalations_db)
    if use_llm is None:
        use_llm = not settings.use_fake
    if hardened and policy is None:
        policy = DefensePolicy()
    if injection is None:
        injection = InjectionDefense()
    if use_llm:
        key = settings.openai_api_key.get_secret_value() if settings.openai_api_key else None
        router: Any = LLMRouter(model=settings.model, api_key=key, client=client)
    else:
        router = StubRouter()
    if (runtime or getattr(settings, "agent_runtime", "loop")) == "graph":
        from src.agents.graph import GraphAgent                  # lazy: graph.py imports this module
        return GraphAgent(tools, router, policy=policy if hardened else None, memory=memory,  # type: ignore[return-value]
                          planner=planner or getattr(settings, "agent_planner", "auto"), approvals=approvals,
                          injection=injection)
    return Agent(tools, router, policy=policy if hardened else None, memory=memory, injection=injection)
