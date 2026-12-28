"""src/agents/toolkit/search_web.py — an external-API tool: web search (W13, course code + capstone fixtures).

Wraps a web-search API (Tavily) so the agent can reach information beyond the 15 publications: news,
other jurisdictions (e.g. the EU AI Act), prices. Web search has cost and latency, so the description tells
the model to use it only when the corpus can't answer.

Offline by default: with no TAVILY_API_KEY the tool returns labelled fixtures from data/web_fixtures.json.
The capstone's fixtures are placeholders that say so; they carry no facts, because invented "search results"
about real regulators would flow into answers as if they were true. Tool SELECTION (KPI 5) is still measured
live: it only needs the router to choose search_web, not real results.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from pydantic import BaseModel, Field

from src.agents.toolkit.base import Tool

FIXTURES_PATH = Path("data/web_fixtures.json")


class SearchWebArgs(BaseModel):
    query: str = Field(..., description="A concise web-search query.")
    max_results: int = Field(3, ge=1, le=5, description="How many results to return.")


class WebResult(BaseModel):
    title: str
    snippet: str


class SearchWebOutput(BaseModel):
    """M3: the typed result. offline = served from data/web_fixtures.json (no TAVILY_API_KEY)."""
    query: str
    offline: bool
    results: list[WebResult] = []
    error: str | None = None


class SearchWebTool(Tool):
    name = "search_web"
    description = (
        "Search the public web and return short result snippets. Use this ONLY when the answer is not in the "
        "Singapore AI and data-governance publications the assistant covers — for current events and news, "
        "other countries' laws (for example the EU AI Act), live prices, or anything published elsewhere. "
        "It has cost and latency, so prefer search_documents or query_sql when they can answer. "
        "Returns titles and snippets, not full pages.")
    Args = SearchWebArgs
    Output = SearchWebOutput
    idempotent = True            # reading search results doesn't change state
    has_side_effects = False
    untrusted_output = True      # W18: web pages are written by anyone
    egress = True                # W18: the query goes to a third-party search API → output filter

    def __init__(self, offline: bool | None = None, fixtures_path: Path | str = FIXTURES_PATH):
        # offline when explicitly set, or when there is no API key available
        self.offline = (not os.environ.get("TAVILY_API_KEY")) if offline is None else offline
        self.fixtures_path = Path(fixtures_path)

    def _fixture(self, query: str, k: int) -> str:
        try:
            data = json.loads(self.fixtures_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            data = {"_default": [{"title": "No fixture", "snippet": "offline stub result."}]}
        results = None
        for key, res in data.items():
            if not key.startswith("_") and key.lower() in query.lower():     # "_default", "_about" are not keys
                results = res
                break
        results = (results or data.get("_default", []))[:k]
        self.last_output = SearchWebOutput(query=query, offline=True, results=[
            WebResult(title=str(r["title"]), snippet=str(r["snippet"])) for r in results])
        lines = [f"[web:{query}] (offline fixture)"]
        for r in results:
            lines.append(f"- {r['title']}: {r['snippet']}")
        return "\n".join(lines)

    def run(self, query: str, max_results: int = 3) -> str:
        if self.offline:
            return self._fixture(query, max_results)
        try:                                     # live path (needs network + TAVILY_API_KEY)
            from tavily import TavilyClient
            client = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])
            resp = client.search(query=query, max_results=max_results)
            lines = [f"[web:{query}]"]
            hits = resp.get("results", [])[:max_results]
            for r in hits:
                lines.append(f"- {r.get('title', '')}: {r.get('content', '')[:160]}")
            self.last_output = SearchWebOutput(query=query, offline=False, results=[
                WebResult(title=str(r.get("title", "")), snippet=str(r.get("content", ""))[:160]) for r in hits])
            return "\n".join(lines)
        except Exception as e:  # noqa: BLE001
            text = self._fixture(query, max_results)
            if self.last_output is not None:
                self.last_output.error = str(e)
            return f"search_web error: {e} (falling back offline)\n" + text
