"""scripts/measure_wk10_cache.py — W10 Core Step 3: what the semantic cache saves, and what it risks.

    python scripts/measure_wk10_cache.py                    # ~1 min, ~$0.01; writes docs/kpi/wk10-cache-results.json
    python scripts/measure_wk10_cache.py --threshold 0.90
    python scripts/measure_wk10_cache.py --near-miss-only    # embeddings only, $0.00001: the false-hit probe

Runs the golden set through rag_answer (the /ask_batched path: retrieval on the app's collection, dense,
k = 3, prompt v2, gpt-4o-mini) with the cache ON as shipped (threshold 0.95 + identifier guard), in its own
database (data/cache_wk10_measure.db, cleared first), so the app's cache is untouched:

    cold        20 golden questions, empty cache: every one runs the full pipeline and is stored
    warm        the same 20 again: the Growth Guide's measurement (identical text, so 100 % hits by construction)
    paraphrase  one hand-checked rewording per question (data/golden_paraphrases.jsonl): a hit on the
                question's OWN original is a true hit; a hit on ANY other question is a FALSE hit

Then, with no LLM calls:
    threshold sweep  cosine of every paraphrase to its own original (should hit) and of every question pair
                     that is NOT the same question (must not hit): hit rate and false-hit pairs per threshold
    Layer 2 probe    the same prompt sent twice at k = 3 and at k = 10: usage.prompt_tokens_details.cached_tokens
    scan cost        cache.lookup time with 20, 1,000 and 10,000 entries (random vectors)
    near-miss probe  NEAR_MISS_PAIRS: the SAME question shape with a different document, year or identifier
                     (W10 Day 1's AC-1042 vs AC-4408). The golden questions are all on different topics, so they
                     cannot show this risk; these pairs can. A hit on any of them would be a false hit.

Cost per answer = what this request paid: the question's embedding always, plus the LLM call on a miss
(cached prompt tokens at the cached rate, src/pipeline/cost.py). Latency = rag_answer wall time.
p95 is nearest-rank (with 20 questions: the 19th slowest).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

THRESHOLDS = (0.80, 0.85, 0.90, 0.92, 0.95, 0.97, 0.98)
NEAR_MISS_PAIRS = [                     # different questions that look alike: none of them may hit
    ("What does Veritas Document 3A assess?", "What does Veritas Document 3C assess?"),
    ("What does MAS Notice FSM-N05 require?", "What does MAS Notice FSM-N06 require?"),
    ("Which companies did the PDPC fine for data breaches in 2026?",
     "Which companies did the PDPC fine for data breaches in 2025?"),
    ("What is the maximum fine under the PDPA?", "What is the maximum fine under the EU AI Act?"),
    ("Does the PDPA Research Exception require consent?",
     "Does the PDPA Business Improvement Exception require consent?"),
    ("What encryption key length is recommended for long-term data retention?",
     "What encryption key length is recommended for data in transit?"),
    ("What are the four dimensions of the Model AI Governance Framework for Agentic AI?",
     "What are the nine dimensions of the Model AI Governance Framework for Generative AI?"),
    ("What default approval is recommended for the Read agent action?",
     "What default approval is recommended for the Bash agent action?"),
]
MEASURE_DB = Path("data/cache_wk10_measure.db")


def pct(values: list[float], p: float) -> float:
    s = sorted(values)
    return s[max(0, math.ceil(p * len(s)) - 1)]


def summarise(rows: list[dict]) -> dict:
    lat = [r["latency_ms"] for r in rows]
    return {"n": len(rows), "hits": sum(r["cache_hit"] for r in rows),
            "p50_ms": round(statistics.median(lat)), "p95_ms": round(pct(lat, 0.95)),
            "cost_total_usd": round(sum(r["cost_usd"] for r in rows), 6),
            "cost_per_query_usd": round(statistics.mean(r["cost_usd"] for r in rows), 7),
            "prompt_tokens_mean": round(statistics.mean(r["prompt_tokens"] for r in rows if not r["cache_hit"]))
            if any(not r["cache_hit"] for r in rows) else None,
            "cached_tokens_total": sum(r["cached_tokens"] for r in rows)}


async def run_pass(label: str, items: list[tuple[str, str]], index, settings) -> list[dict]:
    from src.rag import cache
    from src.rag.naive_rag import embed_question, rag_answer
    rows = []
    for qid, text in items:
        vec, _ = await embed_question(text, index, settings)          # peek: best similarity, hit or not
        best = cache.lookup(vec, threshold=-1, db_path=settings.cache_db, record=False)
        r = await rag_answer(text, index, settings, settings.rag_k)
        rows.append({"pass": label, "id": qid, "question": text, "cache_hit": r.cache_hit,
                     "best_similarity": best["similarity"] if best else None,
                     "best_match": best["matched_question"] if best else None,
                     "matched": r.cache_matched, "latency_ms": round(r.latency_s * 1000),
                     "cost_usd": r.answer.cost_usd, "prompt_tokens": r.usage.get("prompt_tokens", 0),
                     "cached_tokens": r.usage.get("cached_tokens", 0), "answer": r.answer.content})
        print(f"  {label:<10} {qid}  hit={str(r.cache_hit):<5} best_sim={rows[-1]['best_similarity'] or 0:.4f}  "
              f"{rows[-1]['latency_ms']:>5} ms  ${r.answer.cost_usd:.6f}", flush=True)
    return rows


def sweep(golden: list[dict], paraphrases: dict[str, str], vecs: dict[str, np.ndarray]) -> dict:
    from src.rag.cache import specifics
    ids = [g["id"] for g in golden]
    text = {g["id"]: g["question"] for g in golden} | {"p:" + i: q for i, q in paraphrases.items()}
    same = lambda a, b: specifics(text[a]) == specifics(text[b])           # noqa: E731 (the guard's test)
    own = {i: float(vecs[i] @ vecs["p:" + i]) for i in ids if i in paraphrases}
    own_guard_ok = {i: same(i, "p:" + i) for i in own}
    distinct = []                                               # (a, b, cosine, guard lets through)
    keys = ids + ["p:" + i for i in ids if i in paraphrases]
    for x in range(len(keys)):
        for y in range(x + 1, len(keys)):
            a, b = keys[x], keys[y]
            if a.removeprefix("p:") != b.removeprefix("p:"):
                distinct.append((a, b, float(vecs[a] @ vecs[b]), same(a, b)))
    distinct.sort(key=lambda t: -t[2])
    table = [{"threshold": t, "paraphrase_hits": sum(s >= t for s in own.values()),
              "paraphrase_hits_guard": sum(s >= t and own_guard_ok[i] for i, s in own.items()), "of": len(own),
              "false_hit_pairs": sum(s >= t for _, _, s, _ in distinct),
              "false_hit_pairs_guard": sum(s >= t and ok for _, _, s, ok in distinct), "pairs": len(distinct)}
             for t in THRESHOLDS]
    return {"own_pair_similarity": {k: round(v, 4) for k, v in own.items()},
            "own_min": round(min(own.values()), 4), "own_median": round(statistics.median(own.values()), 4),
            "own_max": round(max(own.values()), 4),
            "closest_distinct_pairs": [{"a": a, "b": b, "cosine": round(s, 4)} for a, b, s, _ in distinct[:5]],
            "table": table}


async def layer2_probe(question: str, index, settings) -> list[dict]:
    from src.pipeline.llm import ask_llm
    from src.pipeline.models import Question
    from src.rag.naive_rag import retrieve
    from src.rag.prompt import format_context
    out = []
    for k in (3, 10):
        hits, _ = await retrieve(question, index, settings, k)
        for attempt in (1, 2):
            a = await ask_llm(Question(question=question), settings, context=format_context(hits))
            out.append({"k": k, "call": attempt, **a._usage, "cost_usd": a.cost_usd})
            print(f"  Layer 2  k={k:<2} call {attempt}: prompt {a._usage['prompt_tokens']:>5} tokens, "
                  f"cached {a._usage['cached_tokens']:>5}", flush=True)
    return out


def scan_cost(dim: int, tmp: Path) -> list[dict]:
    from src.rag import cache
    rng = np.random.default_rng(0)
    out = []
    for n in (20, 1000, 10000):
        db = tmp / f"scan_{n}.db"
        db.unlink(missing_ok=True)
        conn = cache._connect(db)
        rows = [(f"id{i}", "answer", f"q{i}", rng.standard_normal(dim).astype(np.float32).tobytes(), "a", "[]", 0,
                 time.time(), None) for i in range(n)]
        conn.executemany("INSERT INTO query_cache VALUES (?,?,?,?,?,?,?,?,?)", rows)
        conn.commit()
        conn.close()
        q = rng.standard_normal(dim)
        times = []
        for _ in range(5):
            t0 = time.perf_counter()
            cache.lookup(q, threshold=0.95, db_path=db, record=False)
            times.append((time.perf_counter() - t0) * 1000)
        out.append({"entries": n, "lookup_ms_median": round(statistics.median(times), 1)})
        print(f"  scan     {n:>6} entries: {out[-1]['lookup_ms_median']} ms per lookup", flush=True)
        db.unlink(missing_ok=True)
    return out


async def near_miss(settings) -> list[dict]:
    from src.rag.cache import specifics
    from src.rag.naive_rag import embed_texts
    flat = [q for pair in NEAR_MISS_PAIRS for q in pair]
    m, _ = await embed_texts(flat, settings)
    out = []
    for i, (a, b) in enumerate(NEAR_MISS_PAIRS):
        sim = float(m[2 * i] @ m[2 * i + 1])
        blocked = specifics(a) != specifics(b)
        out.append({"a": a, "b": b, "cosine": round(sim, 4), "guard_blocks": blocked,
                    "hits_at": [t for t in THRESHOLDS if sim >= t]})
        print(f"  near-miss {sim:.4f}  guard {'BLOCKS' if blocked else 'passes'}  {a!r}  vs  {b!r}", flush=True)
    return out


def print_near_miss(rows: list[dict]) -> None:
    print(f"\n  {'threshold':>9}  near-miss FALSE hits: no guard / with guard")
    for t in THRESHOLDS:
        print(f"  {t:>9}  {sum(t in r['hits_at'] for r in rows):>10}/{len(rows)}"
              f"  {sum(t in r['hits_at'] and not r['guard_blocks'] for r in rows):>10}/{len(rows)}")


async def main(args) -> int:
    load_dotenv(".env")
    if args.near_miss_only:
        from src.pipeline.settings import Settings
        rows = await near_miss(Settings())
        out = Path(args.out)
        data = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
        data["near_miss"] = rows
        out.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        print_near_miss(rows)
        print(f"\nadded near_miss to {out}")
        return 0
    from src.pipeline.settings import Settings
    from src.rag import cache
    from src.rag.naive_rag import embed_texts
    from src.rag.qdrant_store import open_index

    base = Settings()
    settings = base.model_copy(update={"cache_enabled": True, "cache_db": MEASURE_DB,
                                       "cache_threshold": args.threshold, "cache_guard": not args.no_guard})
    index = open_index(str(settings.rag_index))
    golden = [json.loads(line) for line in Path(args.golden_set).read_text().splitlines() if line.strip()]
    paraphrases = {p["id"]: p["paraphrase"] for p in
                   (json.loads(line) for line in Path(args.paraphrases).read_text().splitlines() if line.strip())}
    print(f"index {settings.rag_index} · mode {settings.retrieval_mode} · k {settings.rag_k} · "
          f"threshold {settings.cache_threshold} · guard {settings.cache_guard} · {len(golden)} questions · "
          f"cache db {MEASURE_DB}")

    cache.clear(MEASURE_DB)
    originals = [(g["id"], g["question"]) for g in golden]
    cold = await run_pass("cold", originals, index, settings)
    warm = await run_pass("warm", originals, index, settings)
    para = await run_pass("paraphrase", [(i, paraphrases[i]) for i, _ in originals if i in paraphrases],
                          index, settings)
    by_text = {q: i for i, q in originals}
    for r in para:                                               # true hit = matched its own original
        r["matched_id"] = by_text.get(r["matched"]) if r["matched"] else None
        r["false_hit"] = r["cache_hit"] and r["matched_id"] != r["id"]

    texts = [q for _, q in originals] + [paraphrases[i] for i, _ in originals if i in paraphrases]
    keys = [i for i, _ in originals] + ["p:" + i for i, _ in originals if i in paraphrases]
    matrix, _ = await embed_texts(texts, settings)
    vecs = dict(zip(keys, matrix))
    sw = sweep(golden, paraphrases, vecs)
    l2 = await layer2_probe(golden[0]["question"], index, settings)
    scan = scan_cost(matrix.shape[1], Path("data"))
    nm = await near_miss(settings)

    result = {"settings": {"index": str(settings.rag_index), "mode": settings.retrieval_mode, "k": settings.rag_k,
                           "threshold": settings.cache_threshold, "identifier_guard": settings.cache_guard,
                           "model": settings.model},
              "date": time.strftime("%Y-%m-%d"),
              "passes": {"cold": summarise(cold), "warm": summarise(warm), "paraphrase": summarise(para)},
              "paraphrase_false_hits": sum(r["false_hit"] for r in para),
              "warm_answers_identical": all(c["answer"] == w["answer"] for c, w in zip(cold, warm)),
              "sweep": sw, "layer2": l2, "scan": scan, "near_miss": nm, "rows": cold + warm + para}
    Path(args.out).write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")

    print("\n══ W10 cost + latency (golden set, /ask_batched path) ══\n")
    print(f"  {'pass':<11}{'hits':>6}{'p50':>9}{'p95':>9}{'cost/query':>13}{'total':>11}")
    for name, s in result["passes"].items():
        print(f"  {name:<11}{s['hits']:>3}/{s['n']:<2}{s['p50_ms']:>7}ms{s['p95_ms']:>7}ms"
              f"  ${s['cost_per_query_usd']:>10.7f}  ${s['cost_total_usd']:>8.5f}")
    c, w = result["passes"]["cold"], result["passes"]["warm"]
    print(f"\n  warm vs cold: cost −{100 * (1 - w['cost_total_usd'] / c['cost_total_usd']):.1f}%, "
          f"p50 −{100 * (1 - w['p50_ms'] / c['p50_ms']):.1f}%; warm answers identical to cold: "
          f"{result['warm_answers_identical']}")
    print(f"  paraphrase false hits: {result['paraphrase_false_hits']}")
    print(f"\n  paraphrase ↔ own original cosine: min {sw['own_min']}, median {sw['own_median']}, max {sw['own_max']}")
    print(f"  closest DIFFERENT questions: {sw['closest_distinct_pairs'][0]}")
    print(f"\n  {'threshold':>9}  {'paraphrase hits (no guard / guard)':>36}  {'golden false-hit pairs (no guard / guard)':>42}")
    for t in sw["table"]:
        print(f"  {t['threshold']:>9}  {t['paraphrase_hits']:>17}/{t['of']} {t['paraphrase_hits_guard']:>8}/{t['of']}"
              f"  {t['false_hit_pairs']:>20}/{t['pairs']} {t['false_hit_pairs_guard']:>8}/{t['pairs']}")
    print_near_miss(nm)
    print(f"\nwrote {args.out}")
    return 0


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--golden-set", default="data/golden_set.jsonl")
    p.add_argument("--paraphrases", default="data/golden_paraphrases.jsonl")
    p.add_argument("--threshold", type=float, default=0.95)
    p.add_argument("--out", default="docs/kpi/wk10-cache-results.json")
    p.add_argument("--near-miss-only", action="store_true", help="only the near-miss probe (embeddings, no LLM)")
    p.add_argument("--no-guard", action="store_true", help="measure without the identifier guard")
    return p.parse_args(argv)


if __name__ == "__main__":
    sys.exit(asyncio.run(main(parse_args())))
