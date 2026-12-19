"""src/debug/live_trace.py — W12: a Trace of the capstone's REAL pipeline, stage by stage.

    embed → cache → retrieve → rerank → prompt → generate

It calls the same functions as naive_rag.rag_answer (embed_question, cache.lookup, retrieve with
query_vec, format_context, ask_llm), so a trace shows exactly what the app does, plus the evidence the
W12 workflow needs to ISOLATE the first wrong stage:

  • retrieve: chunk ids, pages, scores, and, for a golden question, whether each chunk is RELEVANT
    (expected document AND an expected page: the page-hit rule since W6) and the page hit@k
  • prompt: the grounding instruction present?, system prompt file, prompt tokens
  • generate: cited chunks (and any cited chunk that wasn't retrieved), tokens, cost, latency

Live: one query costs what the app costs (~$0.00017). The drill's synthetic pipeline is
src/debug/drill_pipeline.py; both produce src/rag/trace.Trace, so they read the same way.
"""
from __future__ import annotations

import time

from src.rag.trace import Trace


def _relevant(hit: dict, expected: dict | None) -> bool | None:
    if not expected or expected.get("out_of_scope"):
        return None
    return any(hit["source"] == s["doc"] and any(hit["page_start"] <= p <= hit["page_end"] for p in s["pages"])
               for s in expected["sources"])


async def trace_query(question: str, index, settings, k: int | None = None, use_cache: bool = False,
                      expected: dict | None = None, ideal_answer: str | None = None) -> Trace:
    """Run one question through the real pipeline and record every stage. `expected`: the golden
    entry's {"sources": [{"doc", "pages"}]} from data/golden_sources.json, to mark relevant chunks."""
    from src.pipeline.llm import ask_llm, count_prompt_tokens, system_messages, user_message
    from src.pipeline.models import Question
    from src.rag import cache
    from src.rag.naive_rag import cited_sources, embed_question, retrieve
    from src.rag.prompt import format_context, instructions_for

    k = k or settings.rag_k
    tr = Trace(question=question)

    t0 = time.perf_counter()
    vec, embed_cost = await embed_question(question, index, settings)
    tr.add("embed", f"question embedded ({index.meta.get('embedder')}, {len(vec)} dims)",
           {"cost_usd": round(embed_cost, 7)}, latency_ms=round((time.perf_counter() - t0) * 1000))

    t0 = time.perf_counter()
    if use_cache:
        best = cache.lookup(vec, threshold=-1, db_path=settings.cache_db, record=False)
        hit = cache.lookup(vec, settings.cache_threshold, settings.cache_db, "answer", True,
                           question if settings.cache_guard else None)
        detail = {"cache_hit": bool(hit), "threshold": settings.cache_threshold,
                  "best_similarity": best["similarity"] if best else None,
                  "best_match": best["matched_question"] if best else None}
        if hit:
            tr.add("cache", "HIT — returned cached answer (retrieve + generate skipped)",
                   {**detail, "cached_at": hit["created_ts"]}, latency_ms=round((time.perf_counter() - t0) * 1000))
            from src.pipeline.models import Answer
            tr.answer = Answer.model_validate_json(hit["answer"]).content
            return tr
        tr.add("cache", "miss — running full pipeline", detail, latency_ms=round((time.perf_counter() - t0) * 1000))
    else:
        tr.add("cache", "bypassed (use_cache=False, as in eval runs)", {"cache_hit": False})

    t0 = time.perf_counter()
    hits, _ = await retrieve(question, index, settings, k, query_vec=vec)
    rel = [_relevant(h, expected) for h in hits]
    detail = {"mode": settings.retrieval_mode, "chunk_ids": [h["chunk_id"] for h in hits],
              "pages": [f"{h['source'][:28]} p.{h['page_start']}" + (f"-{h['page_end']}" if h["page_end"] != h["page_start"] else "")
                        for h in hits],
              "scores": [h["score"] for h in hits]}
    if expected and not expected.get("out_of_scope"):
        detail["relevant"] = rel
        detail["expected"] = [f"{s['doc'][:28]} p.{s['pages']}" for s in expected["sources"]]
    summary = f"top-{len(hits)} by {settings.retrieval_mode}"
    if expected and not expected.get("out_of_scope"):
        summary += f" · page hit@{k}: {'YES' if any(rel) else 'NO'} ({sum(bool(r) for r in rel)}/{len(hits)} relevant)"
    tr.add("retrieve", summary, detail, latency_ms=round((time.perf_counter() - t0) * 1000))

    if settings.retrieval_mode.endswith("_rerank"):
        tr.add("rerank", "cross-encoder reorder (inside retrieve)", {"rerank_scores": [h.get("rerank_score") for h in hits]})
    else:
        tr.add("rerank", f"skipped (mode {settings.retrieval_mode})", {})

    context = format_context(hits)
    msgs = system_messages(settings) + [user_message(question, context, version=settings.prompt_version)]
    prompt_text = "\n".join(m["content"] for m in msgs)
    tr.add("prompt", f"prompt built ({count_prompt_tokens(prompt_text, settings.model)} tokens)",
           {"has_grounding_instruction": instructions_for(settings.prompt_version) in prompt_text,
            "system_prompt": str(settings.system_prompt_file), "context_chars": len(context)})

    t0 = time.perf_counter()
    try:
        answer = await ask_llm(Question(question=question), settings, context=context)
    except Exception as exc:                                    # infra: show it in the trace
        tr.add("generate", f"ERROR — {type(exc).__name__}", {"error": str(exc)[:200]}, ok=False,
               latency_ms=round((time.perf_counter() - t0) * 1000))
        tr.answer = "(no answer returned — generation error)"
        return tr
    raw_sources = list(answer.sources)
    answer.sources = cited_sources(answer, hits)
    usage = answer._usage
    detail = {"model": settings.model, "cited": answer.sources,
              "cited_not_retrieved": [s for s in raw_sources if s.strip("[] ") not in {h["chunk_id"] for h in hits}],
              "confidence": answer.confidence, "prompt_tokens": usage.get("prompt_tokens"),
              "completion_tokens": usage.get("completion_tokens"), "cost_usd": round(answer.cost_usd + embed_cost, 7)}
    if ideal_answer:
        detail["ideal_answer"] = ideal_answer
    tr.add("generate", "answer generated", detail, latency_ms=round((time.perf_counter() - t0) * 1000))
    tr.answer = answer.content
    return tr
