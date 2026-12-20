"""src/agents/agent.py — the agent loop (W13; the course's three_tool_agent.py, with four tools).

The whole of "an agent" is this loop:

    decide (which tool?) → call it → observe the result → decide again → answer

The intelligence is in the router (which tool) and the tools (what they do); the loop runs the cycle until the
router produces a final answer or the step budget runs out. Built by hand, no framework (LangGraph: W16).

Capstone additions: cost and latency per run (router tokens + tool costs, so KPIs 6 and 7 cover the agent too),
the router's name in the result, and default_tools() built around the app's own index and settings.
There are no retries yet: idempotency is declared on every tool so W14's failure handling can use it.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from src.agents.router import Decision, LLMRouter, StubRouter
from src.agents.tools import CalculateTool, QuerySqlTool, SearchDocumentsTool, SearchWebTool, Tool
from src.agents.tools.query_sql import DB_PATH
from src.pipeline.settings import Settings


def default_tools(index, settings: Settings, offline_web: bool | None = None,
                  db_path: Path | str = DB_PATH) -> list[Tool]:
    """The four tools: our corpus, its metadata (structured data), compute, and the web (external API)."""
    return [SearchDocumentsTool(index, settings), QuerySqlTool(db_path), CalculateTool(),
            SearchWebTool(offline=offline_web)]


class Agent:
    def __init__(self, tools: list[Tool], router: Any):
        self.tools = tools
        self.by_name = {t.name: t for t in tools}
        self.router = router

    def run(self, question: str, max_steps: int = 4) -> dict:
        t0 = time.perf_counter()
        history: list[dict] = []          # OpenAI-style assistant/tool turns
        steps: list[dict] = []
        cost = 0.0

        def result(answer: str, stopped: bool) -> dict:
            return {"question": question, "answer": answer, "steps": steps,
                    "tool_used": steps[-1]["tool"] if steps else None, "stopped": stopped,
                    "router": getattr(self.router, "name", type(self.router).__name__),
                    "cost_usd": round(cost, 6), "latency_s": round(time.perf_counter() - t0, 3)}

        for i in range(max_steps):
            decision: Decision = self.router.route(question, self.tools, history)
            cost += decision.cost_usd
            if decision.final is not None:
                return result(decision.final, stopped=False)
            name, args = decision.tool_call
            tool = self.by_name.get(name)
            ok = False
            if tool is None:
                obs = f"error: unknown tool '{name}'"
            else:
                try:
                    obs = tool.call(args)
                    ok = not obs.startswith((f"{name} error", f"{name} DENIED"))
                    cost += tool.last_cost_usd
                except Exception as e:  # noqa: BLE001 - surface to the agent, don't crash
                    obs = f"{name} argument error: {e}"
            steps.append({"tool": name, "args": args, "observation": obs, "ok": ok})
            call_id = f"call_{i}"
            history.append({"role": "assistant", "content": None,
                            "tool_calls": [{"id": call_id, "type": "function",
                                            "function": {"name": name, "arguments": json.dumps(args)}}]})
            history.append({"role": "tool", "tool_call_id": call_id, "content": obs})
        return result("(stopped: max steps reached)", stopped=True)


def build_agent(index, settings: Settings, use_llm: bool | None = None, offline_web: bool | None = None,
                db_path: Path | str = DB_PATH, client=None) -> Agent:
    """The 4-tool agent. use_llm defaults to the real router unless the app runs on the fake LLM (tests)."""
    tools = default_tools(index, settings, offline_web=offline_web, db_path=db_path)
    if use_llm is None:
        use_llm = not settings.use_fake
    if use_llm:
        key = settings.openai_api_key.get_secret_value() if settings.openai_api_key else None
        return Agent(tools, LLMRouter(model=settings.model, api_key=key, client=client))
    return Agent(tools, StubRouter())
