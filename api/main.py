"""api/main.py — Capstone API (W3 contract, W4 internals).

Public contract locked in ADR 0002: Question {question} → Answer
{content, cost_usd, retries} + W4 additive fields {confidence, sources,
schema_version}. Endpoints: POST /ask (stream), POST /ask_batched, GET /health,
GET /metrics (internal).

W4: /ask_batched uses tool-calling (src/pipeline/llm.py) for a structured Answer
with real cost, saved to data/answers.db; /ask streams real LLM tokens; a
tiktoken guard rejects over-long questions with 422 before any LLM call.

W6: naive RAG. When PIPELINE_RAG_INDEX is set, both /ask_batched and /ask
retrieve the top-K chunks first and answer from them (src/rag/naive_rag.py).
`sources` now holds the chunk ids the model cited; /ask ends its stream with
the retrieved passages. The contract is unchanged (schema v1).

W10: a semantic cache (src/rag/cache.py, data/cache.db) sits in front of both endpoints when
retrieval is on (PIPELINE_CACHE=off disables it). A hit skips retrieval and the LLM; /ask then
says in its footer that the answer came from the cache. /metrics reports the cache's size.

W13: POST /agent — the four-tool agent (src/agents): it picks a tool (search_documents, query_sql, calculate,
search_web), runs it, and answers, returning every step. Additive: /ask and /ask_batched are unchanged, and
/agent uses its own response model. Real router: gpt-4o-mini function calling; with PIPELINE_USE_FAKE the
offline StubRouter. The side-DB the SQL tool reads is built from data/document_metadata.csv if missing.
W14: the agent is hardened (ADR 0009): every tool call runs under a DefensePolicy. Each step now carries a
status (ok · degraded · blocked), and the answer a stop_reason (final · max_steps) and any dropped_citations.
Additive fields: contract v1 unchanged.
W15: long-term memory, LIMITED (ADR 0006). /agent takes an optional user_id; with one, the agent loads that user's
allowlisted preference (answer_format; publisher_focus was measured, had no effect, and was dropped) from
data/user_memory.db (git-ignored, created on first use) and handles "remember …" / "forget …" turns.
GET /memory/{user_id} shows what is stored, DELETE forgets it.
DEMO ONLY: there is no authentication, so anyone who knows a user_id can read or wipe it. Without user_id /agent
behaves exactly as in W14. Additive: contract v1 unchanged.
W17 (ADR 0008, graph runtime): planning, reflection and a human-approval gate. A call to the one side-effecting tool
(send_answer_email, a demo outbox) PAUSES the run: /agent answers with stop_reason "awaiting_approval" and an
`approval` {thread_id, tool, args}; POST /agent/approve {thread_id, decision: approve | reject, user_id} resumes it.
Every decision is written to data/approval_log.db (GET /approvals shows the latest; DEMO ONLY, no auth). POST
/agent/stream runs the same agent and streams typed events as NDJSON (planning, tool_call, approval_request,
approval_decision, tool_result, reflection, guard, final). Paused runs live in memory: an API restart loses them.
Additive: /ask and contract v1 unchanged.
W21 (ADR 0001 §28): a paused run holds a 15-minute approval lease. Past it the run is auto-rejected and audited
("expired"), and POST /agent/approve answers 410 Gone. GET /approvals adds lease_s and each waiting run's
expires_in_s. Repeat calls and never-searched chunk ids show up as guard events (repeat_call, provenance).
"""
import asyncio
import json
import logging
from typing import Annotated, AsyncIterator, Iterator, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

# Public models — shared with the pipeline since W4 (src/pipeline/models.py)
from src.pipeline.models import Answer, Question
from src.agents.coordination import LeaseExpired  # W21: stdlib-only module, cheap to import
from src.pipeline.llm import PromptTooLong, ask_llm, check_prompt_size, stream_answer
from src.pipeline.settings import Settings
from src.pipeline.answer_store import connect, save_answer
from src.rag.naive_rag import RagIndex, cache_lookup, cache_store, passages_footer, rag_answer, retrieve
from src.rag.qdrant_store import QDRANT_PREFIX, open_index
from src.rag.prompt import format_context

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)s  %(message)s")
log = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# App
# ─────────────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Capstone API — Singapore AI & Data Governance Assistant",
    description=(
        "Q&A over Singapore AI and data governance frameworks (IMDA, PDPC, MAS). "
        "Structured answers via tool-calling (W4); contract locked in ADR 0002."
    ),
    version="1.0.0",
)

_settings = Settings()        # read once at startup (model, use_fake, retries, key)


def _load_rag_index(settings: Settings):
    """The index, opened once at startup: a Qdrant collection ("qdrant:<name>", W7) or a W6 NumPy
    index path. A configured but missing index stops the server loudly."""
    if settings.rag_index is None:
        log.info("retrieval off (PIPELINE_RAG_INDEX not set): answers come from the model alone")
        return None
    spec = str(settings.rag_index)
    if not spec.startswith(QDRANT_PREFIX) and not settings.rag_index.with_suffix(".npy").exists():
        raise RuntimeError(f"PIPELINE_RAG_INDEX={spec} but no index there; "
                           f"run: python scripts/build_index.py --out {spec}")
    index = open_index(spec)
    log.info("retrieval on: %d chunks from %s (%s), k=%d, mode=%s", len(index), spec,
             index.meta.get("backend", "numpy"), settings.rag_k, settings.retrieval_mode)
    _warm_up(index, settings.retrieval_mode)
    return index


def _warm_up(index, mode: str) -> None:
    """W9: build BM25 and load the cross-encoder at start-up, not on the first user's question.
    A rerank mode without sentence-transformers stops the server here (no silent fallback)."""
    from src.rag.retrieval import bm25_for, get_reranker, needs_bm25, needs_reranker
    if needs_bm25(mode):
        store = bm25_for(index)
        log.info("BM25 ready: %d chunks in %.2f s", len(store.chunks), store.build_seconds)
    if needs_reranker(mode):
        get_reranker()
        log.info("cross-encoder ready")


_index = _load_rag_index(_settings)


def _build_agent():
    """W13: the agent over the same index, built once. Never stops the server: /agent reports if it's off."""
    from scripts.seed_db import ensure_db
    from src.agents.agent import build_agent
    try:
        ensure_db()
        agent = build_agent(_index, _settings)                # W16: graph (default) or loop, per PIPELINE_AGENT_RUNTIME
        if _settings.agent_runtime == "graph":                # load the PII detector now, not on the first question
            from src.agents.graph import pii_detector
            log.info("agent PII guard: %s", pii_detector()[1])
        log.info("agent on: %d tools, router=%s, runtime=%s", len(agent.tools), agent.router.name,
                 _settings.agent_runtime)
        return agent
    except Exception as exc:  # noqa: BLE001 - e.g. no OpenAI key: /ask still works
        log.warning("agent off: %s", exc)
        return None


_agent = _build_agent()


def _too_long(exc: PromptTooLong, question: str) -> HTTPException:
    """422 in the same {"detail": [...]} shape FastAPI uses for validation errors."""
    return HTTPException(status_code=422, detail=[{
        "type": "too_many_tokens", "loc": ["body", "question"],
        "msg": str(exc), "input": question[:80] + ("…" if len(question) > 80 else ""),
    }])


# ─────────────────────────────────────────────────────────────────────────────
# W3 activity — request counter middleware (in memory; resets on restart)
# ─────────────────────────────────────────────────────────────────────────────
request_counts: dict[str, int] = {}


@app.middleware("http")
async def count_requests(request, call_next):
    """Count every request by path before passing it on to the endpoint."""
    path = request.url.path
    request_counts[path] = request_counts.get(path, 0) + 1
    response = await call_next(request)
    return response


# ─────────────────────────────────────────────────────────────────────────────
# /ask_batched — structured Answer (tool-calling), saved to data/answers.db
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/ask_batched", response_model=Answer)
async def ask_batched(q: Question) -> Answer:
    """Structured Answer via tool-calling (W4), saved to data/answers.db."""
    log.info("ask_batched  question=%r", q.question[:80])
    try:
        if _index is not None:                              # W6: retrieve, then answer from the passages
            answer = (await rag_answer(q.question, _index, _settings, _settings.rag_k)).answer
        else:
            answer = await ask_llm(q, _settings)
    except PromptTooLong as exc:
        raise _too_long(exc, q.question)
    with connect(_settings.answers_db) as conn:
        save_answer(
            conn, question=q.question, content=answer.content, retries=answer.retries,
            cost_usd=answer.cost_usd,
            # The course code recorded settings.model even for fake answers; label them honestly.
            model="fake" if _settings.use_fake else _settings.model,
            confidence=answer.confidence, sources=answer.sources,
            schema_version=answer.schema_version,
        )
    return answer


# ─────────────────────────────────────────────────────────────────────────────
# /agent — W13: the tool-calling agent, with every step returned
# ─────────────────────────────────────────────────────────────────────────────

class AgentStep(BaseModel):
    tool: str
    args: dict
    observation: str
    ok: bool
    status: str = "ok"            # W14: ok · degraded (failed, answered without it) · blocked (refused by a defense)
    defense: str | None = None    # W18: which defense blocked it (allowlist · schema · output_filter · approval · …)
    flags: list[str] = []         # W18: instruction-like text the quarantine removed from this tool's output


class AgentQuestion(Question):
    """W15: /agent's request — the shared Question plus an optional user_id (additive; /ask is unchanged)."""
    user_id: str | None = Field(None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$",
                                description="Demo only (no auth): whose remembered preferences to use.")


class AgentAnswer(BaseModel):
    answer: str
    tool_used: str | None
    steps: list[AgentStep]
    stopped: bool                 # True when the step budget ran out before an answer
    stop_reason: str = "final"    # W14: final · max_steps; W16 graph: cost_limit; W17: awaiting_approval
    dropped_citations: list[str] = []   # W14: chunk ids the answer cited that no search returned (removed)
    router: str                   # "llm" (gpt-4o-mini) or "stub" (offline)
    memory_used: bool = False     # W15: the user's stored preferences were added to the prompt
    memory_note: str | None = None  # W15: the reply to a "remember …" / "forget …" turn
    graph_version: str | None = None  # W16: "langgraph" when the graph runtime answered, None for the loop
    pii_redacted: list[str] = []      # W16 graph: placeholder types removed from the question, e.g. ["EMAIL"]
    planned: bool = False             # W17 graph: the meta-decision sent this question to the planner
    plan: list[dict] = []             # W17 graph: the validated, advisory plan [{tool, purpose}]
    reflections: int = 0              # W17 graph: retries the reflection check asked for (max 1)
    answer_guard: str | None = None   # W18: "prompt_leak" when the answer repeated the system prompt and was replaced
    approval: dict | None = None      # W17 graph: {thread_id, tool, args} while stop_reason == awaiting_approval
    approvals: list[dict] = []        # W17 graph: decisions made in this run [{tool, decision, decided_by}]
    cost_usd: float
    latency_s: float
    schema_version: str = "v1"


@app.post("/agent", response_model=AgentAnswer)
async def agent(q: AgentQuestion) -> AgentAnswer:
    """The four-tool agent: decide → call a tool → observe → answer (W13)."""
    try:
        check_prompt_size(q.question, _settings)
    except PromptTooLong as exc:
        raise _too_long(exc, q.question)
    if _agent is None:
        raise HTTPException(status_code=503, detail="the agent is off: see the API log at start-up")
    if q.user_id and _agent.memory is None:
        _agent.memory = _memory()                                 # W15: the store exists only once someone uses it
    result = await asyncio.to_thread(_agent.run, q.question, user_id=q.user_id)   # sync loop; keep the event loop free
    _log_run(result)
    return _answer(result)


def _answer(result: dict) -> AgentAnswer:
    return AgentAnswer(**{k: result[k] for k in AgentAnswer.model_fields if k in result})


def _log_run(result: dict) -> None:
    # W16: the question is logged AFTER the run: on the graph runtime result["question"] is the redacted text
    log.info("agent  question=%r  pii=%s", result["question"][:80], result.get("pii_redacted") or "-")
    log.info("agent  tools=%s  status=%s  stop=%s  planned=%s  cost=$%.5f  %.2fs", [s["tool"] for s in result["steps"]],
             [s.get("status") for s in result["steps"]], result.get("stop_reason"), result.get("planned", False),
             result["cost_usd"], result["latency_s"])


def _ndjson(events: Iterator[dict]) -> Iterator[str]:
    """Typed events → one JSON object per line; the final event carries the same body /agent returns."""
    for e in events:
        if e["type"] == "final":
            _log_run(e["result"])
            e = {"type": "final", "result": _answer(e["result"]).model_dump()}
        yield json.dumps(e, ensure_ascii=False, default=str) + "\n"


@app.post("/agent/stream")
async def agent_stream(q: AgentQuestion) -> StreamingResponse:
    """W17: the agent's work as typed NDJSON events (graph runtime); the loop runtime sends only the final event."""
    try:
        check_prompt_size(q.question, _settings)
    except PromptTooLong as exc:
        raise _too_long(exc, q.question)
    if _agent is None:
        raise HTTPException(status_code=503, detail="the agent is off: see the API log at start-up")
    if q.user_id and _agent.memory is None:
        _agent.memory = _memory()
    if hasattr(_agent, "stream_events"):
        events = _agent.stream_events(q.question, user_id=q.user_id)
    else:                                                          # loop runtime: no node events to stream
        events = iter([{"type": "final", "result": _agent.run(q.question, user_id=q.user_id)}])
    return StreamingResponse(_ndjson(events), media_type="application/x-ndjson")   # sync iterator: run in a thread


class ApprovalDecision(BaseModel):
    """W17: a person's decision on a paused run. Only approve / reject are accepted (the course treated any other
    word, even "Approve", as a silent rejection)."""
    thread_id: str = Field(..., pattern=r"^[0-9a-f]{32}$")
    decision: Literal["approve", "reject"]
    user_id: str | None = Field(None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$",
                                description="Demo only (no auth): who decided, for the audit log.")


@app.post("/agent/approve", response_model=AgentAnswer)
async def agent_approve(d: ApprovalDecision) -> AgentAnswer:
    """W17: resume a run paused at the approval gate. 404 if no run is waiting under that id; W21: 410 if its
    approval lease expired (the run was auto-rejected and audited; a late Approve must not send)."""
    if _agent is None or not hasattr(_agent, "resume"):
        raise HTTPException(status_code=409, detail="approvals need the graph runtime (PIPELINE_AGENT_RUNTIME=graph)")
    try:
        result = await asyncio.to_thread(_agent.resume, d.thread_id, d.decision, d.user_id)
    except LeaseExpired:
        raise HTTPException(status_code=410, detail="this approval expired: the run was auto-rejected after "
                                                    f"{getattr(_agent, 'approval_lease_s', 0):g} s and nothing was sent")
    except KeyError:
        raise HTTPException(status_code=404, detail="no run is waiting for approval under this id (already decided, "
                                                    "unknown, or lost when the API restarted)")
    log.info("agent  approval thread=%s… decision=%s by=%s", d.thread_id[:8], d.decision, d.user_id or "-")
    _log_run(result)
    return _answer(result)


@app.get("/approvals")
async def approvals(limit: Annotated[int, Field(ge=1, le=200)] = 20) -> dict:
    """W17: the latest approval decisions (DEMO ONLY: no authentication) and the runs still waiting."""
    if _agent is None or not hasattr(_agent, "approvals"):
        return {"decisions": [], "pending": 0}
    waiting = _agent.pending()
    return {"decisions": _agent.approvals.rows(limit), "counts": _agent.approvals.counts(),
            "pending": len(waiting), "lease_s": getattr(_agent, "approval_lease_s", None),          # W21
            "waiting": [{"thread_id": t[:8] + "…", "tool": w["tool"], "expires_in_s": w.get("expires_in_s")}
                        for t, w in waiting.items()]}


@app.get("/escalations")
async def escalations(limit: Annotated[int, Field(ge=1, le=200)] = 20) -> dict:
    """W20: the latest escalate_to_human tickets (DEMO ONLY: no authentication). Empty unless
    PIPELINE_AGENT_TOOLS=better gave the agent the tool."""
    tool = _agent.by_name.get("escalate_to_human") if _agent is not None else None
    if tool is None:
        return {"tickets": [], "counts": {}, "enabled": False}
    return {"tickets": tool.log.rows(limit), "counts": tool.log.counts(), "enabled": True}


# ─────────────────────────────────────────────────────────────────────────────
# /memory — W15: see and forget a user's remembered preferences (DEMO ONLY: no auth)
# ─────────────────────────────────────────────────────────────────────────────

_MEMORY_DB = None            # None → src.agents.memory.DEFAULT_DB (data/user_memory.db); tests point it elsewhere
_memory_store = None


def _memory():
    """The memory store, opened on first use, so data/user_memory.db exists only if someone uses memory."""
    global _memory_store
    if _memory_store is None:
        from src.agents.memory import DEFAULT_DB, MemoryStore
        _memory_store = MemoryStore(_MEMORY_DB or DEFAULT_DB)
    return _memory_store


class MemoryView(BaseModel):
    user_id: str
    preferences: dict[str, str]           # key → value, after the TTL is applied
    allowed: dict[str, list[str]]         # what can be remembered, and the values each key takes
    ttl_days: int
    schema_version: str = "v1"


_USER_ID = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")


def _view(user_id: str) -> MemoryView:
    from src.agents.memory import ALLOWED, TTL_DAYS, load_for_prompt
    state, _ = load_for_prompt(_memory(), user_id)
    return MemoryView(user_id=user_id, preferences={k: f.value for k, f in state.facts.items()},
                      allowed={k: list(v) for k, v in ALLOWED.items()}, ttl_days=TTL_DAYS)


@app.get("/memory/{user_id}", response_model=MemoryView)
async def memory_get(user_id: Annotated[str, _USER_ID]) -> MemoryView:
    """What the agent remembers about this user (W15). Demo only: no authentication."""
    return _view(user_id)


@app.delete("/memory/{user_id}", response_model=MemoryView)
async def memory_forget(user_id: Annotated[str, _USER_ID]) -> MemoryView:
    """Forget everything stored about this user (W15; user-controlled forgetting, PDPA)."""
    _memory().clear(user_id)
    log.info("memory  cleared one user's preferences")
    return _view(user_id)


# ─────────────────────────────────────────────────────────────────────────────
# /health — liveness probe
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    """Liveness probe."""
    return {"status": "ok"}


# ─────────────────────────────────────────────────────────────────────────────
# /ask — streamed text/plain, real LLM tokens (W4)
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/ask")
async def ask(q: Question):
    """Streaming /ask — the contracted endpoint. Real LLM tokens since W4."""
    log.info("ask  question=%r", q.question[:80])
    try:
        check_prompt_size(q.question, _settings)            # reject before the stream starts
    except PromptTooLong as exc:
        raise _too_long(exc, q.question)
    if _index is None:
        return StreamingResponse(stream_answer(q.question, _settings), media_type="text/plain")
    vec = None
    if _settings.cache_enabled:                             # W10: semantic cache first
        vec, _, hit = await cache_lookup(q.question, _index, _settings, "stream")
        if hit:
            return StreamingResponse(_stream_cached(hit), media_type="text/plain")
    hits, _ = await retrieve(q.question, _index, _settings, _settings.rag_k, query_vec=vec)
    return StreamingResponse(_stream_with_passages(q.question, hits, vec), media_type="text/plain")


async def _stream_with_passages(question: str, hits: list[dict], vec=None) -> AsyncIterator[str]:
    """The streamed answer, then the passages it was given (a stream can't carry a sources field).

    W10: once the stream has finished, the answer is stored in the semantic cache (when `vec` is set).
    """
    parts: list[str] = []
    async for token in stream_answer(question, _settings, context=format_context(hits)):
        parts.append(token)
        yield token
    yield passages_footer(hits)
    text = "".join(parts).strip()
    if vec is not None and text:                            # only a complete answer is cached
        await cache_store(question, vec, text, hits, _settings, "stream")


async def _stream_cached(hit: dict) -> AsyncIterator[str]:
    """A cache hit: the stored answer in one piece, then a footer saying where it came from."""
    yield hit["answer"]
    yield passages_footer(hit["hits"], cached=hit)


# ─────────────────────────────────────────────────────────────────────────────
# W3 activity — /metrics: per-path request counts since the process started
# ─────────────────────────────────────────────────────────────────────────────
@app.get("/metrics")
async def metrics():
    return {
        "endpoints": request_counts,
        "total": sum(request_counts.values()),
        # W6: is retrieval on? (/health stays exactly {"status": "ok"}: the W3 contract test pins it)
        "retrieval": ({"chunks": len(_index), "k": _settings.rag_k, "index": str(_settings.rag_index),
                       "mode": _settings.retrieval_mode, "neighbours": list(_settings.rag_neighbours)}
                      if _index is not None else None),
        # W10: semantic cache size and hits (None when off or retrieval is off)
        "cache": (_cache_stats() if _index is not None and _settings.cache_enabled else None),
        # W13: the agent (None when off)
        "agent": ({"tools": [t.name for t in _agent.tools], "router": _agent.router.name,
                   "runtime": _settings.agent_runtime,                       # W16: loop | graph
                   "tool_set": _settings.agent_tools,                        # W20: base | better
                   "planner": getattr(_agent, "planner", None),              # W17: auto | always | off (graph)
                   "pending_approvals": len(_agent.pending()) if hasattr(_agent, "pending") else None,
                   # W18: which prompt-injection layers are on (None = off)
                   "injection": (vars(_agent.injection) if getattr(_agent, "injection", None) is not None else None),
                   # W14: circuit-breaker state per guarded tool (None when the agent runs unhardened)
                   "breakers": ({n: b.state for n, b in _agent.policy.breakers.items()}
                                if _agent.policy is not None else None)}
                  if _agent is not None else None),
    }


def _cache_stats() -> dict:
    from src.rag import cache
    return {**cache.stats(_settings.cache_db), "threshold": _settings.cache_threshold,
            "identifier_guard": _settings.cache_guard, "db": str(_settings.cache_db)}
