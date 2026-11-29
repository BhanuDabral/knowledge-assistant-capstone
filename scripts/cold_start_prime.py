"""scripts/cold_start_prime.py — W10 Stretch B: pre-fill the semantic cache before first user traffic.

    python scripts/cold_start_prime.py                      # generate + prime into data/cache_primed.db + measure
    python scripts/cold_start_prime.py --db data/cache.db   # prime the APP's cache (only after reviewing the answers)

1. Generate: for each live document, gpt-4o-mini writes --per-doc questions an employee might ask, from
   the document's title and a few of its chunks (data/cold_start_questions.jsonl).
2. Prime: each question goes through rag_answer with the cache on, so the full pipeline answers it once
   and the answer is stored. Declined answers ("I don't know …") are removed again: a cached decline
   would be served with confidence until the next document update.
3. Review file: docs/wk10-cold-start-primed.md lists every primed question, answer and source, for a person
   to check BEFORE the cache goes live (cache.remove() drops a rejected one).
4. Measure: would the primed cache have served the golden questions, or their paraphrases? Peeks with the
   shipped threshold and identifier guard; nothing is counted as a hit.
Cost: ~$0.01 for 30 questions (generation + one RAG answer each).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

QUESTIONS_FILE = Path("data/cold_start_questions.jsonl")
REVIEW_FILE = Path("docs/wk10-cold-start-primed.md")
DECLINE = re.compile(r"don.t know|do not know|not (contain|provide|include|mention)|no information", re.I)
GEN_PROMPT = ("You write FAQ questions for a company Q&A assistant over Singapore AI and data-governance documents. "
              "From the document title and excerpts, write {n} short, distinct questions an employee would "
              "realistically ask that THESE excerpts answer. Plain wording, one sentence each. "
              'Return JSON: {{"questions": ["...", "..."]}}')


def doc_samples(chunks: list[dict], k: int = 4) -> dict[str, dict]:
    """Per document: its title and k chunks spread evenly through it (first, …, last)."""
    by_doc: dict[str, list[dict]] = defaultdict(list)
    for c in chunks:
        by_doc[c["source"]].append(c)
    out = {}
    for src, cs in sorted(by_doc.items()):
        cs.sort(key=lambda c: (c.get("page_start", 0), c["chunk_id"]))
        step = max(1, len(cs) // k)
        out[src] = {"title": cs[0].get("title") or Path(src).stem, "chunks": cs[::step][:k]}
    return out


async def generate(samples: dict[str, dict], per_doc: int, settings) -> list[dict]:
    from openai import AsyncOpenAI
    client = AsyncOpenAI(api_key=settings.openai_api_key.get_secret_value(), timeout=60)
    rows = []
    for src, s in samples.items():
        excerpts = "\n\n".join(c["text"][:700] for c in s["chunks"])
        resp = await client.chat.completions.create(
            model="gpt-4o-mini", temperature=0, response_format={"type": "json_object"},
            messages=[{"role": "system", "content": GEN_PROMPT.format(n=per_doc)},
                      {"role": "user", "content": f"TITLE: {s['title']}\n\nEXCERPTS:\n{excerpts}"}])
        for q in json.loads(resp.choices[0].message.content)["questions"][:per_doc]:
            rows.append({"source": src, "question": q.strip()})
        print(f"  generated {per_doc} for {src[:70]}", flush=True)
    return rows


async def main(args) -> int:
    load_dotenv(".env")
    from src.pipeline.settings import Settings
    from src.rag import cache
    from src.rag.naive_rag import embed_question, rag_answer
    from src.rag.qdrant_store import open_index

    settings = Settings().model_copy(update={"cache_enabled": True, "cache_db": Path(args.db)})
    index = open_index(str(settings.rag_index))
    if args.regenerate or not QUESTIONS_FILE.exists():
        rows = await generate(doc_samples(index.all_chunks()), args.per_doc, settings)
        QUESTIONS_FILE.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    rows = [json.loads(line) for line in QUESTIONS_FILE.read_text().splitlines() if line.strip()]
    print(f"{len(rows)} questions · priming {settings.cache_db} · threshold {settings.cache_threshold} "
          f"· guard {settings.cache_guard}")

    t0, cost, primed, declined = time.perf_counter(), 0.0, [], []
    for r in rows:
        res = await rag_answer(r["question"], index, settings, settings.rag_k)
        cost += res.answer.cost_usd
        entry = {**r, "answer": res.answer.content, "sources": res.answer.sources, "was_hit": res.cache_hit}
        if DECLINE.search(res.answer.content):
            cache.remove(r["question"], "answer", settings.cache_db)
            declined.append(entry)
        else:
            primed.append(entry)
    seconds = time.perf_counter() - t0
    print(f"primed {len(primed)}, declined and removed {len(declined)}, ${cost:.5f}, {seconds:.0f} s")

    golden = [json.loads(line) for line in Path("data/golden_set.jsonl").read_text().splitlines() if line.strip()]
    para = {p["id"]: p["paraphrase"] for p in (json.loads(line) for line in
                                               Path("data/golden_paraphrases.jsonl").read_text().splitlines() if line)}
    probes = [(g["id"], g["question"]) for g in golden] + [("p:" + i, q) for i, q in para.items()]
    sims, hits = [], []
    for pid, q in probes:
        vec, _ = await embed_question(q, index, settings)
        best = cache.lookup(vec, threshold=-1, db_path=settings.cache_db, record=False)
        hit = cache.lookup(vec, threshold=settings.cache_threshold, db_path=settings.cache_db, record=False,
                           question=q if settings.cache_guard else None)
        sims.append((best["similarity"] if best else 0.0, pid, q, best["matched_question"] if best else None))
        if hit:
            hits.append((pid, q, hit["matched_question"], hit["similarity"]))
    sims.sort(reverse=True)
    print(f"golden + paraphrase probes served by the primed cache: {len(hits)}/{len(probes)}")
    print(f"best similarity per probe: max {sims[0][0]:.4f}, median {statistics.median(s for s, *_ in sims):.4f}")
    for s, pid, q, m in sims[:5]:
        print(f"  {s:.4f}  {pid:<6} {q[:60]!r}  ~  {m[:60]!r}")

    lines = ["# W10 Stretch B — primed cache entries for review", "",
             "> Generated by `scripts/cold_start_prime.py`. Review every answer before priming the APP's cache;",
             "> drop a rejected one with `cache.remove(question)`.", "",
             f"{len(primed)} primed · {len(declined)} declined (removed, not cached) · ${cost:.5f} · "
             f"{seconds:.0f} s · {time.strftime('%Y-%m-%d')}", "",
             "| # | Document | Question | Answer (first 160 chars) | Sources |", "|---|---|---|---|---|"]
    for i, e in enumerate(primed + declined, 1):
        status = "" if e in primed else " **(declined: not cached)**"
        ans = e["answer"][:160].replace("|", "/").replace("\n", " ")
        lines.append(f"| {i} | {e['source'][:40]} | {e['question']}{status} | {ans} | "
                     f"{', '.join(e['sources']) or '—'} |")
    REVIEW_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    Path(args.out).write_text(json.dumps({
        "primed": len(primed), "declined": len(declined), "cost_usd": round(cost, 6), "seconds": round(seconds),
        "probes": len(probes), "probe_hits": hits, "top_similarities": sims[:10],
        "median_best_similarity": round(statistics.median(s for s, *_ in sims), 4)}, indent=1, ensure_ascii=False),
        encoding="utf-8")
    print(f"wrote {QUESTIONS_FILE}, {REVIEW_FILE}, {args.out}")
    return 0


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--db", default="data/cache_primed.db", help="cache to prime (the app's is data/cache.db)")
    p.add_argument("--per-doc", type=int, default=2)
    p.add_argument("--regenerate", action="store_true", help="write new questions even if the file exists")
    p.add_argument("--out", default="docs/kpi/wk10-cold-start-results.json")
    return p.parse_args(argv)


if __name__ == "__main__":
    sys.exit(asyncio.run(main(parse_args())))
