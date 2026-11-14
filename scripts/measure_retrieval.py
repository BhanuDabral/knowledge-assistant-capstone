"""scripts/measure_retrieval.py — W9 Core Step 2: retrieval quality per mode on the golden set.

    python scripts/measure_retrieval.py                                  # all modes, qdrant:capstone_chunks_v2
    python scripts/measure_retrieval.py --index data/index/v2-sentence-meta --modes dense hybrid_rerank
    python scripts/measure_retrieval.py --delta docs/wk9-precision-delta.md   # also write the per-question table
    python scripts/measure_retrieval.py --hyde --modes dense dense_rerank hybrid_rerank   # W9 Stretch: HyDE vectors

Retrieval only: no answer, no judge. Cost: one embedding per question (~$0.00002 in all).

The golden set records the expected document and pages (data/golden_sources.json), not chunk ids, so
a chunk is RELEVANT when it comes from an expected document and its page span overlaps an expected
page: the same rule as the page-hit KPI since W6 (W9 decision). Per mode, over the 18 answerable
questions:
    doc@3    a top-3 chunk comes from an expected document (the course's retrieval hit rate)
    hit@3    a top-3 chunk is relevant  (= the Growth Guide's "precision@3": 1 if any relevant in top-k)
    hit@5    the same in the top 5
    MRR@10   mean of 1 / rank of the first relevant chunk in the top 10 (0 if none): rewards ranking it higher
    prec@3   share of the top 3 that is relevant (true precision; stricter than hit@3)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

from src.eval.golden import load_golden  # noqa: E402
from src.eval.rag_metrics import load_golden_sources  # noqa: E402
from src.pipeline.settings import Settings  # noqa: E402
from src.rag.naive_rag import EMBED_MODEL, embed_texts  # noqa: E402
from src.rag.qdrant_store import open_index  # noqa: E402
from src.rag.retrieval import MODES, bm25_for, get_reranker, needs_bm25, needs_reranker, ranked  # noqa: E402


def relevant(hit: dict, expected: dict) -> bool:
    return any(hit["source"] == s["doc"] and any(hit["page_start"] <= p <= hit["page_end"] for p in s["pages"])
               for s in expected["sources"])


def from_doc(hit: dict, expected: dict) -> bool:
    return any(hit["source"] == s["doc"] for s in expected["sources"])


def score(hits: list[dict], expected: dict) -> dict:
    rel = [relevant(h, expected) for h in hits]
    first = next((i + 1 for i, r in enumerate(rel) if r), None)
    return {"doc@3": any(from_doc(h, expected) for h in hits[:3]), "hit@3": any(rel[:3]), "hit@5": any(rel[:5]),
            "rr": 1 / first if first else 0.0, "first_rank": first, "prec@3": sum(rel[:3]) / 3}


def summarise(rows: list[dict]) -> dict:
    n = len(rows)
    return {"doc@3": sum(r["doc@3"] for r in rows), "hit@3": sum(r["hit@3"] for r in rows),
            "hit@5": sum(r["hit@5"] for r in rows), "MRR@10": round(sum(r["rr"] for r in rows) / n, 3),
            "prec@3": round(sum(r["prec@3"] for r in rows) / n, 3), "n": n}


def main(args) -> int:
    load_dotenv(".env")
    settings = Settings()
    golden = [e for e in load_golden(args.golden_set)]
    sources = load_golden_sources(args.sources)
    answerable = [e for e in golden if not sources[e.id].get("out_of_scope")]
    index = open_index(args.index)
    model = index.meta.get("embedder", EMBED_MODEL)
    vecs, cost = asyncio.run(embed_texts([e.question for e in answerable], settings, model))
    passages = [None] * len(answerable)
    if args.hyde:                       # W9 Stretch: dense search uses the hypothetical answer's embedding
        from src.rag.query_rewrite import hyde_vector

        async def all_hyde():
            return await asyncio.gather(*(hyde_vector(e.question, settings, model) for e in answerable))
        out = asyncio.run(all_hyde())
        vecs, passages = [o[0] for o in out], [o[2] for o in out]
        cost += sum(o[1] for o in out)
    t0 = time.perf_counter()
    if any(needs_bm25(m) for m in args.modes):
        bm25_for(index)
    bm25_load = round(time.perf_counter() - t0, 2)
    if any(needs_reranker(m) for m in args.modes):
        get_reranker()
    print(f"index {args.index}: {len(index)} chunks · {len(answerable)} answerable questions · "
          f"{'HyDE drafts + ' if args.hyde else ''}query embeddings ${cost:.5f} · BM25 load {bm25_load}s\n")

    results = {}
    for mode in args.modes:
        rows, times = [], []
        for i, (e, v) in enumerate(zip(answerable, vecs)):
            t = {}
            hits = ranked(e.question, v, index, mode, t)
            rows.append({"id": e.id, "question": e.question, **score(hits, sources[e.id]), "hyde": passages[i],
                         "top3": [{k: h.get(k) for k in ("chunk_id", "source", "page_start", "page_end", "score",
                                                          "dense_rank", "bm25_rank", "rerank_score")} for h in hits[:3]],
                         "ms": t})
            times.append(t)
        stage_ms = {k: round(statistics.median(t[k] for t in times if k in t), 1) for k in times[0]}
        results[mode] = {"summary": summarise(rows), "stage_ms_median": stage_ms, "rows": rows}

    print(f"{'mode':15s} {'doc@3':>6s} {'hit@3':>6s} {'hit@5':>6s} {'MRR@10':>7s} {'prec@3':>7s}   median ms per stage")
    for mode, r in results.items():
        s = r["summary"]
        print(f"{mode:15s} {s['doc@3']:>3}/{s['n']} {s['hit@3']:>3}/{s['n']} {s['hit@5']:>3}/{s['n']} "
              f"{s['MRR@10']:>7.3f} {s['prec@3']:>7.3f}   {r['stage_ms_median']}")

    if args.json:
        Path(args.json).write_text(json.dumps({"index": args.index, "bm25_load_s": bm25_load,
                                               "results": results}, indent=1), encoding="utf-8")
        print(f"\nwrote {args.json}")
    if args.delta:
        write_delta(Path(args.delta), results, args.base, args.new)
        print(f"wrote {args.delta}")
    return 0


def write_delta(path: Path, results: dict, base: str, new: str) -> None:
    """The Growth Guide's per-question table: base mode vs new mode, rank of the first relevant chunk."""
    b, n = {r["id"]: r for r in results[base]["rows"]}, {r["id"]: r for r in results[new]["rows"]}
    rank = lambda r: str(r["first_rank"]) if r["first_rank"] else "—"   # noqa: E731
    lines = [f"# W9 precision delta — per question ({base} → {new})", "",
             "> Generated by `scripts/measure_retrieval.py --delta`. Relevant = a chunk overlapping an expected page of",
             "> an expected document. **Rank** = position of the first relevant chunk in the top 10 (— = none).",
             "> hit@3 = the Growth Guide's precision@3 (1 if any relevant chunk is in the top 3).", "",
             f"| Q | Question | {base} rank | {new} rank | {base} hit@3 | {new} hit@3 | Change |", "|---|---|---|---|---|---|---|"]
    for qid in b:
        x, y = b[qid], n[qid]
        change = ("FIXED" if y["hit@3"] and not x["hit@3"] else "BROKE" if x["hit@3"] and not y["hit@3"]
                  else "better rank" if (y["first_rank"] or 99) < (x["first_rank"] or 99)
                  else "worse rank" if (y["first_rank"] or 99) > (x["first_rank"] or 99) else "same")
        lines.append(f"| {qid} | {x['question'][:70]}… | {rank(x)} | {rank(y)} | {int(x['hit@3'])} | {int(y['hit@3'])} | {change} |")
    sb, sn = results[base]["summary"], results[new]["summary"]
    lines += ["", "| Metric | " + base + " | " + new + " |", "|---|---|---|"]
    for m in ("doc@3", "hit@3", "hit@5", "MRR@10", "prec@3"):
        fmt = (lambda v: f"{v}/{sb['n']}") if m in ("doc@3", "hit@3", "hit@5") else (lambda v: f"{v:.3f}")
        lines.append(f"| {m} | {fmt(sb[m])} | {fmt(sn[m])} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--index", default="qdrant:capstone_chunks_v2")
    p.add_argument("--modes", nargs="+", default=list(MODES), choices=MODES)
    p.add_argument("--golden-set", default="data/golden_set.jsonl")
    p.add_argument("--sources", default="data/golden_sources.json")
    p.add_argument("--json", help="write every row (top-3, ranks, timings) to this JSON file")
    p.add_argument("--delta", help="write the per-question markdown table here")
    p.add_argument("--base", default="dense")
    p.add_argument("--new", default="hybrid_rerank")
    p.add_argument("--hyde", action="store_true", help="W9 Stretch: embed an LLM-drafted answer instead of the question")
    return p.parse_args(argv)


if __name__ == "__main__":
    sys.exit(main(parse_args()))
