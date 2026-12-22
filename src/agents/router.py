"""src/agents/router.py — deciding which tool to call (W13).

Given a question, the tools and the turns so far, a router returns either a TOOL CALL (name + arguments) or a
FINAL ANSWER.

  LLMRouter  — the real thing: OpenAI function calling picks the tool (gpt-4o-mini, the capstone's model).
  StubRouter — a deterministic, offline stand-in that routes by keyword, so the loop, the selection harness and
               the tests run with no API key. It is a test double for the MECHANICS, not a router to measure:
               its keywords are written by hand, so its selection accuracy says nothing about tool design.
  ScriptedRouter (W14) — the course's MockLLM "script" mode: fixed decisions in order, or a function. It mocks the
               LLM for tests and the failure gauntlet: deterministic, free, milliseconds.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Callable

from src.agents.tools.base import Tool
from src.pipeline.cost import compute_cost_usd


@dataclass
class Decision:
    tool_call: tuple[str, dict] | None = None
    final: str | None = None
    cost_usd: float = 0.0                         # capstone: what this routing step cost (LLMRouter)
    usage: dict = field(default_factory=dict)

    @staticmethod
    def call(name: str, **args) -> "Decision":
        return Decision(tool_call=(name, args))

    @staticmethod
    def answer(text: str) -> "Decision":
        return Decision(final=text)


# ─── scripted router: mock the LLM (W14) ────────────────────────────────────
class ScriptedRouter:
    """Returns the script's decisions in order (then a final "(no more scripted responses)"), or, given `fn`,
    whatever fn(question, tools, history) returns — e.g. a model that never stops calling tools."""

    name = "scripted"

    def __init__(self, script: list[Decision] | None = None,
                 fn: Callable[[str, list[Tool], list[dict]], Decision] | None = None):
        self.script = list(script or [])
        self.fn = fn
        self.calls = 0

    def route(self, question: str, tools: list[Tool], history: list[dict], context: str = "") -> Decision:
        self.calls += 1
        self.last_context = context               # W15: what memory added to the system prompt (tests read it)
        if self.fn is not None:
            return self.fn(question, tools, history)
        return self.script.pop(0) if self.script else Decision(final="(no more scripted responses)")


# ─── deterministic offline router ───────────────────────────────────────────
class StubRouter:
    """Routes by keyword; one tool call, then a final answer from the observation. Deterministic."""

    name = "stub"

    def route(self, question: str, tools: list[Tool], history: list[dict], context: str = "") -> Decision:
        if any(m.get("role") == "tool" for m in history):            # a tool already ran → answer
            obs = next(m["content"] for m in reversed(history) if m.get("role") == "tool")
            return Decision(final=f"Based on the tool result: {obs}")

        q = question.lower()
        names = {t.name for t in tools}

        # 1) arithmetic → calculate
        if "calculate" in names and re.search(r"\d\s*[-+*/%]\s*\d|percent|%|how much is", q):
            return Decision(tool_call=("calculate", {"expression": self._extract_expr(question)}))

        # 2) facts about the documents → query_sql
        sql_signals = ("number of document",
                       "which publisher", "what version", "which version", "most pages", "fewest pages",
                       "last revised", "when was", "what year", "published in", "list the", "chunk",
                       "most recent document", "oldest document")
        counting = re.search(r"how many\b.*\b(documents?|publications?|pages)\b", q)
        if "query_sql" in names and (counting or any(s in q for s in sql_signals)):
            return Decision(tool_call=("query_sql", {"sql": self._canned_sql(q),
                                                     "purpose": "answer a document-metadata question"}))

        # 3) outside the corpus → search_web
        web_signals = ("news", "today", "this week", "current price", "price of", "latest news", "eu ai act",
                       "gdpr", "united states", "european", " uk ", "announce")
        if "search_web" in names and any(s in q for s in web_signals):
            return Decision(tool_call=("search_web", {"query": question, "max_results": 3}))

        # default: the corpus. (The course defaults to search_web; for this assistant the 15 publications are
        # the primary source, and search_web is the exception.)
        if "search_documents" in names:
            return Decision(tool_call=("search_documents", {"query": question, "k": 3}))
        if "search_web" in names:
            return Decision(tool_call=("search_web", {"query": question, "max_results": 3}))
        return Decision(tool_call=(tools[0].name, {}))

    @staticmethod
    def _extract_expr(question: str) -> str:
        """The arithmetic in a question. Course bug: "15% of 890" came out as "15" (the regex stops at the
        word "of"), so the right tool returned the wrong number. "X% of Y" now becomes "X / 100 * Y".
        Course bug 2: the match had to start with a digit, so "(320 + 480) * 2" lost its "(".
        """
        q = re.sub(r"(?<=\d),(?=\d{3})", "", question)                     # 1,000,000 → 1000000
        pct = re.search(r"(\d+(?:\.\d+)?)\s*%\s*of\s*(\d+(?:\.\d+)?)", q)
        if pct:
            return f"{pct.group(1)} / 100 * {pct.group(2)}"
        m = re.search(r"[\(0-9][0-9\.\s\+\-\*/%\(\)]*[0-9\)]", q)         # may start with "(" (course bug)
        return (m.group(0).strip() if m else "0")

    # publisher words → the exact stored value (the course's department mapping upper-cased "Finance" to
    # 'FINANCE', so every Finance query returned 0 rows; a lookup table can't drift from the data)
    _PUBLISHER = {"pdpc": "= 'PDPC'", "mas": "= 'MAS'", "imda": "LIKE '%IMDA%'"}

    @classmethod
    def _canned_sql(cls, q: str) -> str:
        """A safe SELECT of the right SHAPE for the question type (the selection harness checks only the tool)."""
        if "most pages" in q or "fewest pages" in q:
            order = "DESC" if "most" in q else "ASC"
            return f"SELECT title, pages FROM document_metadata ORDER BY pages {order} LIMIT 1"
        if "version" in q:
            return "SELECT title, version, issued, revised FROM document_metadata ORDER BY title"
        if "revised" in q or "when was" in q or "year" in q:
            return "SELECT title, issued, revised, year FROM document_metadata ORDER BY year DESC"
        for word, cond in cls._PUBLISHER.items():
            if re.search(rf"\b{word}\b", q):
                return f"SELECT COUNT(*) AS n FROM document_metadata WHERE publisher {cond}"
        return "SELECT COUNT(*) AS total_documents FROM document_metadata"


# ─── real OpenAI function-calling router ────────────────────────────────────
SYSTEM_PROMPT = (
    "You are a helpful assistant with tools. Use a tool when it can answer the question; otherwise answer "
    "directly. Prefer internal tools over web search when they suffice. "
    # capstone: grounding, from prompt v2 — it shapes the final answer, not which tool is picked
    "When you answer from search_documents passages, cite the chunk ids you used in square brackets, and if "
    "the passages do not answer the question, say so instead of guessing.")


class LLMRouter:
    """OpenAI function calling chooses the tool. Needs OPENAI_API_KEY.

    The system prompt is the course's, kept generic on purpose: which tool gets picked should come from the
    tool DESCRIPTIONS, so KPI 5 measures them (the W13 lesson), not routing rules hidden in the prompt.
    """

    name = "llm"

    def __init__(self, model: str = "gpt-4o-mini", api_key: str | None = None, client=None):
        if client is None:
            from openai import OpenAI
            client = OpenAI(api_key=api_key)
        self.client = client
        self.model = model
        self.system = SYSTEM_PROMPT

    def route(self, question: str, tools: list[Tool], history: list[dict], context: str = "") -> Decision:
        system = self.system + ("\n\n" + context if context else "")      # W15: remembered preferences, if any
        messages = [{"role": "system", "content": system}, {"role": "user", "content": question}, *history]
        resp = self.client.chat.completions.create(
            model=self.model, messages=messages, tools=[t.openai_schema() for t in tools],
            tool_choice="auto", parallel_tool_calls=False, temperature=0)
        usage = {"prompt_tokens": resp.usage.prompt_tokens, "completion_tokens": resp.usage.completion_tokens} \
            if getattr(resp, "usage", None) else {}
        cost = compute_cost_usd(self.model, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))
        msg = resp.choices[0].message
        if msg.tool_calls:
            call = msg.tool_calls[0]
            try:
                args = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {"_unparsed": call.function.arguments}
            return Decision(tool_call=(call.function.name, args), cost_usd=cost, usage=usage)
        return Decision(final=msg.content or "", cost_usd=cost, usage=usage)
