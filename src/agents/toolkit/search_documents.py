"""src/agents/toolkit/search_documents.py — the capstone's own tool: search the 15 publications (W13).

The course's three tools never read the corpus itself; this one does. It is the W6–W12 retrieval exposed to
the agent: embed the query with the index's model, dense top-k over the app's index (Qdrant
capstone_chunks_v2 in production), live chunks only, optionally filtered by publisher or year (W8 payload
filters). It returns passages with their chunk ids, so the agent's answer can cite them.

Dense, not the configurable PIPELINE_RETRIEVAL mode: dense is what ships (ADR 0003 §8) and the hybrid modes
don't take payload filters. The /ask path (prompt v2, semantic cache) is unchanged; this tool only retrieves.
Synchronous by design: the agent loop is sync and the API runs it in a worker thread.

W14: failures are RAISED as typed errors, not returned as text, so the DefensePolicy can act on them: a timeout,
a dropped connection, a 429 or a 5xx from OpenAI or Qdrant → TransientError (retried; repeated → circuit
breaker); anything else (no index, a bad filter, a 401) → PermanentError (fast-fail). Returned as text, the
course's way, a Qdrant timeout would never be retried and the step would be reported as ok.
"""
from __future__ import annotations

from typing import Literal

import numpy as np
from pydantic import BaseModel, Field

from src.agents.defenses import PermanentError, RateLimited, TransientError
from src.agents.toolkit.base import Tool
from src.pipeline.cost import compute_embed_cost_usd
from src.pipeline.settings import Settings
from src.rag.naive_rag import LOCAL_MODELS, _check_embedder, embed_local, fake_embed

PUBLISHERS = ("PDPC", "IMDA", "MAS", "AI Verify Foundation & IMDA")      # exact payload values
PASSAGE_CHARS = 600
_TRANSIENT_STATUS = {408, 425, 429, 500, 502, 503, 504}
_TRANSIENT_NAMES = ("timeout", "timedout", "connect", "ratelimit", "serviceunavailable", "internalserver",
                    "remoteprotocol", "readerror")


def as_failure(exc: Exception) -> Exception:
    """Classify an error from OpenAI / Qdrant / httpx without importing them: by HTTP status, then class name."""
    if isinstance(exc, (TransientError, PermanentError)):
        return exc
    status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    if status == 429:
        return RateLimited(f"429 rate limited: {exc}")
    names = "".join(c.__name__.lower() for c in type(exc).__mro__)
    if status in _TRANSIENT_STATUS or isinstance(exc, (TimeoutError, ConnectionError)) \
            or any(n in names for n in _TRANSIENT_NAMES):
        return TransientError(f"{type(exc).__name__}: {exc}")
    return PermanentError(f"{type(exc).__name__}: {exc}")


class SearchDocumentsArgs(BaseModel):
    query: str = Field(..., description="What to look for, in the words a passage would use, e.g. "
                                        "'FEAT fairness principles' or 'PDPA research exception conditions'.")
    k: int = Field(3, ge=1, le=8, description="How many passages to return (default 3).")
    publisher: Literal["PDPC", "IMDA", "MAS", "AI Verify Foundation & IMDA"] | None = Field(
        None, description="Only search one publisher's documents. Leave empty to search all 15.")
    min_year: int | None = Field(None, ge=2000, le=2100,
                                 description="Only documents from this year or later, e.g. 2024.")


class Passage(BaseModel):
    chunk_id: str
    source: str
    page_start: int | None = None
    page_end: int | None = None
    text: str


class SearchDocumentsOutput(BaseModel):
    """M3: the typed result. text is the passage as the model sees it (cut to PASSAGE_CHARS)."""
    query: str
    filters: dict = {}
    passages: list[Passage] = []


class SearchDocumentsTool(Tool):
    name = "search_documents"
    description = (
        "Search the 15 Singapore AI and data-governance publications the assistant covers (from PDPC, IMDA and "
        "MAS) and return the most relevant passages, each with its chunk id, document and pages. Use this for "
        "what the documents SAY: principles, requirements, definitions, obligations, recommended practices. "
        "Cite the chunk ids you rely on. Do NOT use it for counts, dates, versions or page numbers of the "
        "documents themselves (use query_sql), for arithmetic (use calculate), or for news and other "
        "countries' laws (use search_web).")
    Args = SearchDocumentsArgs
    Output = SearchDocumentsOutput
    idempotent = True            # a search reads; same query → same passages
    has_side_effects = False
    untrusted_output = True      # W18: corpus passages are data (a poisoned document is the indirect-injection path)

    def __init__(self, index, settings: Settings):
        self.index = index
        self.settings = settings

    def _embed(self, text: str):
        model = _check_embedder(self.index, self.settings)
        if self.settings.use_fake:
            return fake_embed([text])[0], 0.0
        if model in LOCAL_MODELS:
            return embed_local([text], model)[0], 0.0
        from openai import OpenAI
        key = self.settings.openai_api_key.get_secret_value() if self.settings.openai_api_key else None
        resp = OpenAI(api_key=key).embeddings.create(model=model, input=[text])
        tokens = resp.usage.prompt_tokens if resp.usage else 0
        vec = np.asarray(resp.data[0].embedding, dtype=np.float32)
        return vec / (np.linalg.norm(vec) or 1.0), compute_embed_cost_usd(model, tokens)

    def run(self, query: str, k: int = 3, publisher: str | None = None, min_year: int | None = None) -> str:
        if self.index is None:
            raise PermanentError("retrieval is off (PIPELINE_RAG_INDEX is not set)")
        filters = {}
        if publisher:
            filters["publisher"] = publisher
        if min_year:
            filters["year"] = {"gte": min_year}
        try:
            vec, self.last_cost_usd = self._embed(query)
            hits = self.index.search(vec, k, filters or None)
        except Exception as e:  # noqa: BLE001 - typed for the DefensePolicy (W14), which reports it to the agent
            raise as_failure(e) from e
        self.last_output = SearchDocumentsOutput(query=query, filters=filters, passages=[
            Passage(chunk_id=str(h["chunk_id"]), source=str(h["source"]), page_start=h.get("page_start"),
                    page_end=h.get("page_end"), text=" ".join(h["text"].split())[:PASSAGE_CHARS]) for h in hits])
        if not hits:
            return "search_documents: no passages matched" + (f" (filters: {filters})" if filters else "") + "."
        lines = [f"search_documents: {len(hits)} passages for {query!r}"]
        for h in hits:
            pages = f"p.{h['page_start']}" + (f"–{h['page_end']}" if h.get("page_end") != h["page_start"] else "")
            text = " ".join(h["text"].split())
            lines.append(f"[{h['chunk_id']}] {h['source']} {pages}: {text[:PASSAGE_CHARS]}")
        return "\n".join(lines)
