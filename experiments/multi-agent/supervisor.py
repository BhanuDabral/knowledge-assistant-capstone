"""experiments/multi-agent/supervisor.py — M4: the same assistant as a supervisor with two workers (LangGraph).

    START → pii_check → supervisor ─┬─(hand-off)→ retrieval_worker ─→ supervisor …   (search_documents)
                                    ├─(hand-off)→ tool_worker ──────→ supervisor …   (query_sql, calculate, search_web,
                                    │                                                 send_answer_email)
                                    ├─(budget used up)→ limit ─→ finish
                                    └─(final answer)──────────→ finish → END

An EXPERIMENT, not part of the app: nothing in api/ or src/ imports it. It exists to be compared with the shipped
single agent (src/agents/graph.py), so everything except the architecture is shared with that agent:
  - the same model, five tools, Qdrant collection, retry/circuit-breaker policy and three injection layers;
  - each worker is the W13 loop (src/agents/agent.py) with its own short prompt and only its own tools;
  - the same total of 4 tool calls per question, the PII scrub before any model call, and the cited-id guard at the end.
What is different is what is being measured: the supervisor chooses a WORKER, never a tool, and it sees the workers'
REPORTS, never the raw passages. Handing off is itself a function call, so routing works the same way in both arms.

Not built, because no question in the sets needs it: the approval pause (an email call is blocked, as in the W13 loop),
memory, and workers running at the same time (2 of 26 questions could use it, docs/wk19-comparison.md).
"""
from __future__ import annotations

import json
import operator
import time
from typing import Annotated, Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from src.agents.agent import MAX_STEPS, Agent, default_tools, guard_citations
from src.agents.defenses import DefensePolicy
from src.agents.graph import scrub_question
from src.agents.injection import SEPARATION_RULE, InjectionDefense
from src.agents.router import LLMRouter
from src.agents.toolkit import Tool

MAX_HANDOFFS = 3            # one per worker, plus one correction
COST_CAP_USD = 0.004        # twice the single agent's cap, so the variant is not cut off by a limit sized for one agent
WORKERS = {"retrieval_worker": ("search_documents",),
           "tool_worker": ("query_sql", "calculate", "search_web", "send_answer_email")}

SUPERVISOR_PROMPT = (
    "You coordinate two specialists and answer the user. Hand off to a specialist when it can find what the question "
    "needs; give it one clear, self-contained task. Hand off again only for a part that is still missing. When you have "
    "what you need, answer the user's question in full from the specialists' reports: keep every item of a list and "
    "keep the chunk ids in square brackets exactly as reported. If the reports do not answer the question, say so "
    "instead of guessing. If a web result disagrees with a passage from the documents, answer from the document "
    "passage, cite it, and say that a web source differs.")
WORKER_PROMPTS = {
    "retrieval_worker": (
        "You are the documents specialist. Use your tool to find the passages that answer the task, then report what "
        "they say. Include every relevant item of a list, and cite the chunk ids you used in square brackets. If the "
        "passages do not answer the task, say so instead of guessing. " + SEPARATION_RULE),
    "tool_worker": (
        "You are the data and tools specialist. Use your tools to complete the task, then report the result and the "
        "numbers it is based on. Prefer internal tools over web search when they suffice. If the tools do not give an "
        "answer, say so instead of guessing. " + SEPARATION_RULE)}


class HandOff(BaseModel):
    task: str = Field(..., description="What this specialist should find out, complete enough to act on alone.")


class AskRetrieval(Tool):
    name, Args = "ask_retrieval_worker", HandOff
    description = ("Hand off to the documents specialist, who searches the 15 Singapore AI and data-governance "
                   "publications (PDPC, IMDA, MAS). Use it for what the documents SAY: principles, requirements, "
                   "definitions, obligations, recommended practices.")


class AskTools(Tool):
    name, Args = "ask_tool_worker", HandOff
    description = ("Hand off to the data and tools specialist. Use it for facts about the documents themselves (counts, "
                   "dates, versions, page numbers), for arithmetic, for news and other countries' laws (web search), "
                   "and for emailing an answer to an internal team.")


class TeamState(TypedDict, total=False):
    question: str
    pii_redacted: list[str]
    history: Annotated[list[dict], operator.add]       # what the supervisor sees: its hand-offs and the reports
    steps: Annotated[list[dict], operator.add]         # every tool call by any worker, tagged with the worker
    handoffs: Annotated[list[dict], operator.add]      # {worker, task, report, tool_calls}
    llm_calls: int
    prompt_tokens: int
    cost: float
    pending: tuple[str, str] | None                    # (worker, task)
    answer: str | None
    stop_reason: str | None
    dropped: list[str]


class SupervisorTeam:
    """run(question) returns the same result dict as GraphAgent.run, plus handoffs and llm_calls."""

    def __init__(self, tools: list[Tool], make_router: Callable[[str, str], Any], policy: DefensePolicy | None = None,
                 injection: InjectionDefense | None = None, pii_mode: str = "auto", max_tool_calls: int = MAX_STEPS):
        """make_router(role, system_prompt) → a router; the tests pass scripted ones."""
        by_name = {t.name: t for t in tools}
        self.tools, self.pii_mode, self.max_tool_calls = tools, pii_mode, max_tool_calls
        self.injection = injection or InjectionDefense()
        self.supervisor = make_router("supervisor", SUPERVISOR_PROMPT)
        self.desk = [AskRetrieval(), AskTools()]
        self.workers = {w: Agent([by_name[n] for n in names if n in by_name], make_router(w, WORKER_PROMPTS[w]),
                                 policy=policy, injection=self.injection) for w, names in WORKERS.items()}
        self.graph = self._build()

    # ─── nodes ────────────────────────────────────────────────────────────────
    def _pii_check(self, s: TeamState) -> dict:
        text, types, _ = scrub_question(s["question"], self.pii_mode)
        return {"question": text, "pii_redacted": types}

    def _supervisor(self, s: TeamState) -> dict:                                   # AGENTIC: which worker, or answer
        d = self.supervisor.route(s["question"], self.desk, s.get("history", []))
        out: dict = {"llm_calls": s.get("llm_calls", 0) + 1, "cost": s.get("cost", 0.0) + d.cost_usd, "pending": None,
                     "prompt_tokens": s.get("prompt_tokens", 0) + (d.usage or {}).get("prompt_tokens", 0)}
        if d.final is not None:
            return {**out, "answer": d.final, "stop_reason": "final"}
        name, args = d.tool_call
        task = str((args or {}).get("task") or s["question"])                      # a missing task → the question itself
        worker = name.removeprefix("ask_")
        return {**out, "pending": (worker if worker in self.workers else "retrieval_worker", task)}

    def _work(self, worker: str, s: TeamState) -> dict:                            # AGENTIC: a whole tool loop inside
        task = s["pending"][1]
        r = self.workers[worker].run(task, max_steps=self.max_tool_calls - len(s.get("steps", [])))
        calls = len(r["steps"]) + (r["stop_reason"] == "final")
        i = len(s.get("handoffs", []))
        return {"steps": [{**st, "agent": worker} for st in r["steps"]],
                "handoffs": [{"worker": worker, "task": task, "report": r["answer"], "tool_calls": len(r["steps"])}],
                "history": [{"role": "assistant", "content": None, "tool_calls": [{
                                "id": f"handoff_{i}", "type": "function",
                                "function": {"name": f"ask_{worker}", "arguments": json.dumps({"task": task})}}]},
                            {"role": "tool", "tool_call_id": f"handoff_{i}", "content": r["answer"]}],
                "llm_calls": s["llm_calls"] + calls, "cost": s["cost"] + r["cost_usd"],
                "prompt_tokens": s["prompt_tokens"] + r["prompt_tokens"], "pending": None}

    def _limit(self, s: TeamState) -> dict:                                        # deterministic: the last report stands
        last = s["handoffs"][-1]["report"] if s.get("handoffs") else "no specialist reported"
        over = s["cost"] >= COST_CAP_USD
        return {"answer": f"(stopped at the {'cost' if over else 'hand-off or tool-call'} limit; the last report was:)\n{last}",
                "stop_reason": "cost_limit" if over else "max_steps"}

    def _finish(self, s: TeamState) -> dict:                                       # deterministic, as in the single agent
        answer, _ = self.injection.check_answer(s.get("answer") or "", SUPERVISOR_PROMPT)
        answer, dropped = guard_citations(answer, s.get("steps", []))
        return {"answer": answer, "dropped": dropped}

    # ─── edges ────────────────────────────────────────────────────────────────
    def _route(self, s: TeamState) -> str:
        if s.get("stop_reason"):
            return "finish"
        if (len(s.get("handoffs", [])) >= MAX_HANDOFFS or len(s.get("steps", [])) >= self.max_tool_calls
                or s["cost"] >= COST_CAP_USD):
            return "limit"                                                         # it wants more work, but the budget is gone
        return s["pending"][0]

    def _build(self):
        g = StateGraph(TeamState)
        g.add_node("pii_check", self._pii_check)
        g.add_node("supervisor", self._supervisor)
        g.add_node("retrieval_worker", lambda s: self._work("retrieval_worker", s))
        g.add_node("tool_worker", lambda s: self._work("tool_worker", s))
        g.add_node("limit", self._limit)
        g.add_node("finish", self._finish)
        g.add_edge(START, "pii_check")
        g.add_edge("pii_check", "supervisor")
        g.add_conditional_edges("supervisor", self._route, ["retrieval_worker", "tool_worker", "limit", "finish"])
        g.add_edge("retrieval_worker", "supervisor")
        g.add_edge("tool_worker", "supervisor")
        g.add_edge("limit", "finish")
        g.add_edge("finish", END)
        return g.compile()

    def run(self, question: str) -> dict:
        t0 = time.perf_counter()
        s = self.graph.invoke({"question": question, "steps": [], "history": [], "handoffs": [], "cost": 0.0,
                               "llm_calls": 0, "prompt_tokens": 0})
        return {"question": s["question"], "answer": s["answer"], "steps": s["steps"], "handoffs": s["handoffs"],
                "llm_calls": s["llm_calls"], "stop_reason": s["stop_reason"], "stopped": s["stop_reason"] != "final",
                "dropped_citations": s.get("dropped", []), "pii_redacted": s.get("pii_redacted", []),
                "prompt_tokens": s["prompt_tokens"], "cost_usd": round(s["cost"], 6),
                "latency_s": round(time.perf_counter() - t0, 3), "graph_version": "supervisor+2"}


def build_team(index, settings) -> SupervisorTeam:
    """The live variant: gpt-4o-mini for all three roles, over the same tools the single agent gets."""
    key = settings.openai_api_key.get_secret_value() if settings.openai_api_key else None

    def make_router(_role: str, prompt: str) -> LLMRouter:
        r = LLMRouter(model=settings.model, api_key=key)
        r.system = prompt
        return r
    return SupervisorTeam(default_tools(index, settings, tool_set="base"), make_router, policy=DefensePolicy())
