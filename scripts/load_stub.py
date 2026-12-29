"""scripts/load_stub.py — W22: local stand-ins for OpenAI and Qdrant Cloud, for load tests at $0.

The capstone's API runs unchanged (same code, same clients) and only its two upstream URLs point here:
OPENAI_BASE_URL and QDRANT_URL. `python -m scripts.load_test --mode stub` sets that up.

Latencies are the live ones measured on 2026-12-29 (docs/kpi/wk22-rules.md): embedding ~0.5 s, search ~0.11 s, first
token ~1.5 s, then ~160 tokens over ~2 s. What the stub does NOT have: rate limits, network jitter, slow days. So it
measures one thing, the limits of our own code. Provider limits need a live run.
"""
from __future__ import annotations

import asyncio
import json
import random

from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

EMBED_S, SEARCH_S, FIRST_TOKEN_S, STREAM_S = (0.40, 0.65), (0.105, 0.120), (1.2, 1.8), (1.8, 2.2)
TOKENS, WRITES, DIM = 160, 20, 1536          # 160 one-token events, sent in 20 writes to keep the stub itself cheap

app = FastAPI(title="load-test stand-ins (OpenAI + Qdrant)")
_VECTOR = [round(1 / DIM ** 0.5, 6)] * DIM
_POINTS = [{"id": i, "version": 0, "score": 0.8 - i / 100,
            "payload": {"chunk_id": f"stub-guide:p{i + 1}:c{i}", "source": "Stub Guide.pdf", "page_start": i + 1,
                        "page_end": i + 1, "text": "A synthetic passage about responsible AI. " * 11,
                        "embedder": "text-embedding-3-small", "chunker": "stub"}} for i in range(3)]


def _ok(result) -> dict:
    return {"result": result, "status": "ok", "time": 0.001}


async def _wait(span: tuple[float, float]) -> None:
    await asyncio.sleep(random.uniform(*span))


# ─── OpenAI ─────────────────────────────────────────────────────────────────
@app.post("/v1/embeddings")
async def embeddings(req: Request):
    body = await req.json()
    await _wait(EMBED_S)
    n = len(body["input"]) if isinstance(body["input"], list) else 1
    if body.get("encoding_format") == "base64":               # the SDK's default
        import base64
        import struct
        vec = base64.b64encode(struct.pack(f"<{DIM}f", *_VECTOR)).decode()
    else:
        vec = _VECTOR
    return {"object": "list", "model": body["model"], "usage": {"prompt_tokens": 15 * n, "total_tokens": 15 * n},
            "data": [{"object": "embedding", "index": i, "embedding": vec} for i in range(n)]}


@app.post("/v1/chat/completions")
async def chat(req: Request):
    body = await req.json()

    def event(delta: dict, finish=None, usage=None, choices=True) -> str:
        return "data: " + json.dumps({
            "id": "stub", "object": "chat.completion.chunk", "created": 0, "model": body["model"], "usage": usage,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}] if choices else []}) + "\n\n"

    async def stream():
        await _wait(FIRST_TOKEN_S)
        pause = random.uniform(*STREAM_S) / WRITES
        for _ in range(WRITES):
            yield event({"content": "word "}) * (TOKENS // WRITES)
            await asyncio.sleep(pause)
        yield event({}, finish="stop")
        yield event({}, choices=False, usage={"prompt_tokens": 520, "completion_tokens": TOKENS,
                                              "total_tokens": 520 + TOKENS})
        yield "data: [DONE]\n\n"
    return StreamingResponse(stream(), media_type="text/event-stream")


# ─── Qdrant: only the calls /ask and start-up make ──────────────────────────
@app.get("/")
async def root():
    return {"title": "qdrant - vector search engine", "version": "1.15.0"}


@app.get("/collections/{name}/exists")
async def exists(name: str):
    return _ok({"exists": True})


@app.get("/collections/{name}")
async def collection(name: str):
    return _ok({"status": "green", "optimizer_status": "ok", "indexed_vectors_count": 3, "points_count": 3,
                "segments_count": 1,
                "config": {"params": {"vectors": {"size": DIM, "distance": "Cosine"}},
                           "hnsw_config": {"m": 16, "ef_construct": 100, "full_scan_threshold": 10000},
                           "optimizer_config": {"deleted_threshold": 0.2, "vacuum_min_vector_number": 1000,
                                                "default_segment_number": 0, "flush_interval_sec": 5}},
                "payload_schema": {"deleted_at": {"data_type": "float", "points": 0}}})


@app.post("/collections/{name}/points/scroll")
async def scroll(name: str):
    return _ok({"points": [{"id": p["id"], "payload": p["payload"]} for p in _POINTS[:1]], "next_page_offset": None})


@app.post("/collections/{name}/points/count")
async def count(name: str):
    return _ok({"count": len(_POINTS)})


@app.post("/collections/{name}/points/query")
async def query(name: str):
    await _wait(SEARCH_S)
    return _ok({"points": _POINTS})
