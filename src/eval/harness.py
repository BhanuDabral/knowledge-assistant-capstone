"""src/eval/harness.py — W11: build the eval rows once, two ways (the course's harness, on the capstone).

Row shape (identical offline and live):
    {"id", "question", "answer", "contexts": [str, ...], "ground_truth", "bucket", "notes",
     "cache_hit", "latency_ms", "cost_usd", "sources": [chunk ids cited], "kb_version"}

OFFLINE  synthetic rows from the capstone golden set (deterministic, no API): two relevant context
         halves + one distractor, with the course's three seeded failures mapped onto this golden set:
           g019 (EU AI Act fine: not in the corpus)  → the answer invents a figure    (hallucination)
           g015 (multi-document MGF question)        → second half never retrieved    (multi-hop miss)
           g005 (SAFR's role)                        → a thin fragment retrieved      (weak retrieval)
LIVE     the real app: naive_rag.rag_answer (the /ask_batched path: dense, k = 3, prompt v2,
         gpt-4o-mini), cache BYPASSED by default so every answer is fresh (W10 rule for evals).
         Contexts are the full text of the chunks the answer was given.

Capstone changes from the course's version: the course harness imports src.rag.qdrant_rag.ask_rag
and runs hybrid retrieval a second time to get context text; here rag_answer already returns the
hits it answered from, text included, so contexts are exactly what the model saw (no second
retrieval that could differ). kb_version is "<collection>@<KB_VERSION>", e.g.
"capstone_chunks_v2@2026-Q4": the collection AND its content version.
"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

from src.eval.golden import GoldenEntry, bucket_of, load_golden

GOLDEN_PATH = Path("data/golden_set.jsonl")
PARAPHRASES_PATH = Path("data/golden_paraphrases.jsonl")
OFFLINE_KB_VERSION = "offline-synthetic"
_DISTRACTOR = ("The office kitchen is restocked every Monday morning and the building "
               "reception desk is open from eight until six.")
_SEEDED = {"g019": "hallucination", "g015": "multi-hop miss", "g005": "weak retrieval"}


def _split_two(text: str) -> tuple[str, str]:
    words = text.split()
    mid = max(1, len(words) // 2)
    return " ".join(words[:mid]), " ".join(words[mid:])


def synth_row(entry: GoldenEntry, index: int) -> dict:
    """One deterministic (answer, contexts) pair; the seeded rows are degraded on purpose."""
    gt = entry.ideal_answer
    c1, c2 = _split_two(gt)
    contexts, answer = [c1, c2, _DISTRACTOR], gt
    if entry.id == "g019":                        # answers from memory instead of declining
        answer = ("Under the EU AI Act, using a prohibited AI practice can be fined up to thirty five million "
                  "euros or seven percent of worldwide annual turnover, whichever is higher.")
    elif entry.id == "g015":
        contexts = [c1, _DISTRACTOR]
    elif entry.id == "g005":
        contexts = [c1[: max(1, len(c1) // 2)], _DISTRACTOR]
    cache_hit = index < 13                        # ~65 % warm hit rate, as the course's synthetic run
    return {"id": entry.id, "question": entry.question, "answer": answer, "contexts": contexts,
            "ground_truth": gt, "bucket": bucket_of(entry.notes), "notes": entry.notes,
            "cache_hit": cache_hit, "latency_ms": 184 if cache_hit else 785,
            "cost_usd": 0.000041 if cache_hit else 0.000412, "sources": [], "kb_version": OFFLINE_KB_VERSION}


def live_kb_version(index) -> str:
    from src.ingest.pipeline import KB_VERSION            # heavy import (presidio): live only
    return f"{getattr(index, 'collection', 'numpy-index')}@{KB_VERSION}"


async def live_rows(golden: list[GoldenEntry], index, settings, k: int = 3, use_cache: bool = False,
                    questions: dict[str, str] | None = None, progress=print) -> list[dict]:
    """Run the app on each golden entry (or on `questions[id]`, e.g. a paraphrase) and record the row."""
    from src.rag.naive_rag import rag_answer
    kb = live_kb_version(index)
    rows = []
    for e in golden:
        q = (questions or {}).get(e.id, e.question)
        r = await rag_answer(q, index, settings, k, use_cache=use_cache)
        rows.append({"id": e.id, "question": q, "answer": r.answer.content,
                     "contexts": [h.get("text", "") for h in r.hits if h.get("text")],
                     "ground_truth": e.ideal_answer, "bucket": bucket_of(e.notes), "notes": e.notes,
                     "cache_hit": r.cache_hit, "latency_ms": round(r.latency_s * 1000),
                     "cost_usd": round(r.answer.cost_usd, 7), "sources": list(r.answer.sources),
                     "retrieved": [h.get("chunk_id") for h in r.hits],
                     "neighbours": [n for h in r.hits for n in h.get("neighbours", [])], "kb_version": kb})
        progress(f"  {e.id}  hit={r.cache_hit!s:<5} {rows[-1]['latency_ms']:>5} ms  ${r.answer.cost_usd:.6f}")
    return rows


# ─── W20: the same golden rows from the /agent path ──────────────────────────
AGENT_PATHS = {"base": "single_agent_w18", "better": "better_tools_single_agent"}   # eval_results.path values
_PASSAGE_LINE = re.compile(r"^\[([a-z0-9][a-z0-9._-]*:p\d+:c\d+)\][^:\n]*:\s(.*)$", re.M)


def agent_contexts(steps: list[dict]) -> tuple[list[str], list[str]]:
    """(passage texts, chunk ids) an agent run read: every ok search_documents / get_passage_context step, in order,
    one entry per chunk id (the longest text seen wins: get_passage_context shows more of a chunk). Read from the
    RAW observation the step keeps (src/agents/agent.py), not the quarantined text the model was shown."""
    from src.agents.agent import CITABLE_TOOLS
    texts: dict[str, str] = {}
    for st in steps:
        if st.get("tool") in CITABLE_TOOLS and st.get("status") == "ok":
            for cid, text in _PASSAGE_LINE.findall(st.get("observation", "")):
                if len(text) > len(texts.get(cid, "")):
                    texts[cid] = text
    return list(texts.values()), list(texts)


def agent_row(entry: GoldenEntry, result: dict, kb: str, path: str, question: str | None = None) -> dict:
    """One golden row from an agent result dict (Agent.run / GraphAgent.run), shaped like live_rows' rows."""
    contexts, ids = agent_contexts(result.get("steps", []))
    steps = result.get("steps", [])
    return {"id": entry.id, "question": question or entry.question, "answer": result.get("answer") or "",
            "contexts": contexts, "ground_truth": entry.ideal_answer, "bucket": bucket_of(entry.notes),
            "notes": entry.notes, "cache_hit": False, "latency_ms": round(result.get("latency_s", 0.0) * 1000),
            "cost_usd": round(result.get("cost_usd", 0.0), 7),
            "sources": sorted({c.split(":p")[0] for c in ids}), "retrieved": ids, "kb_version": kb, "path": path,
            "tool_steps": [{"tool": st["tool"], "status": st["status"]} for st in steps],
            "escalated": any(st["tool"] == "escalate_to_human" and st["status"] == "ok" for st in steps),
            "stop_reason": result.get("stop_reason"), "planned": bool(result.get("planned")),
            "dropped_citations": result.get("dropped_citations") or []}


def agent_rows(golden: list[GoldenEntry], agent, kb: str, path: str, progress=print) -> list[dict]:
    """Run the agent on each golden question (no memory, no user id) and record the row."""
    rows = []
    for e in golden:
        r = agent_row(e, agent.run(e.question), kb, path)
        rows.append(r)
        tools = " → ".join(f"{t['tool']}{'' if t['status'] == 'ok' else '(' + t['status'] + ')'}" for t in r["tool_steps"])
        progress(f"  {e.id}  {r['latency_ms']:>5} ms  ${r['cost_usd']:.6f}  {tools or '(no tool)'}"
                 f"{'  ESCALATED' if r['escalated'] else ''}{'  ' + r['stop_reason'] if r['stop_reason'] != 'final' else ''}")
    return rows


def build_rows(offline: bool, golden: list[GoldenEntry] | None = None, index=None, settings=None,
               k: int = 3) -> list[dict]:
    golden = golden or load_golden(GOLDEN_PATH)
    if offline:
        return [synth_row(e, i) for i, e in enumerate(golden)]
    return asyncio.run(live_rows(golden, index, settings, k))
