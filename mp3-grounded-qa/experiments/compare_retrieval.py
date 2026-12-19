"""Which chunking / top-k puts the ANSWER SECTION in front of the model?

Why: the baseline eval showed a story-level hit rate of 1.0, yet two answerable
questions were refused and one was answered wrongly, because the section holding
the answer ranked outside the top 3. Story-level "hit" cannot see that, so this
script measures section-level recall against hand-labelled `gold_sections`.

Decision rule (fixed before running): pick the config with the most gold-section
hits over the 11 answerable questions (eval + probe set); ties → k=3 over k=5,
then the config closest to the starter. Result: fixed_800 at k=5 (11/11). Also report the top-score gap between
answerable and should-abstain questions, which is what the threshold must split.

Embedding-only (no chat calls): 4 ingests of 41-73 chunks + 19 query embeddings, < $0.01.
Uses temporary collections mp3_exp_* (deleted afterwards); mp3_sherlock is untouched.

    source .env && python experiments/compare_retrieval.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mp3_grounded_qa as m  # noqa: E402


def starter_chunk_document(doc):
    """Verbatim copy of the starter's chunker (cross-section overlap bug included)."""
    chunks, section, buf = [], doc["title"], ""

    def flush():
        nonlocal buf
        if buf.strip():
            chunks.append({"source": doc["source"], "title": doc["title"], "section": section, "text": buf.strip()})
        buf = ""

    for para in doc["text"].split("\n\n"):
        para = para.strip()
        if not para:
            continue
        if m._is_header(para):
            flush(); section = para; continue
        if len(buf) + len(para) + 1 > 500:
            flush()
            if chunks:
                buf = chunks[-1]["text"][-80:] + " "
        buf += para + " "
    flush()
    return chunks


def fixed_chunker(size):
    def run(doc):
        m.TARGET_CHUNK_SIZE = size
        return m.chunk_document(doc)
    return run


CONFIGS = [  # name, chunker
    ("starter_500", starter_chunk_document),
    ("fixed_500", fixed_chunker(500)),
    ("fixed_800", fixed_chunker(800)),
    ("fixed_1200", fixed_chunker(1200)),
]


def load(path):
    return [json.loads(l) for l in Path(path).read_text().splitlines() if l.strip()]


def main():
    m._require_clients()
    questions = (load(ROOT / "data/predefined_questions.jsonl") + load(ROOT / "data/learner_questions.jsonl")
                 + load(ROOT / "data/threshold_probe.jsonl"))
    gold = {  # predefined questions carry no gold_sections field; labelled here from the corpus
        "q1_red_headed_league_assistant": ["The Identity of the Assistant"],
        "q2_speckled_band_weapon": ["The Explanation"],
        "q3_scandal_bohemia_adler": ["The Photograph"],
        "q4_engineers_thumb_press": ["The Coining Operation"],
    }
    for q in questions:
        if q.get("gold_sections"):
            gold[q["id"]] = q["gold_sections"]

    qvecs = m.embed_texts([q["question"] for q in questions])
    docs = m.load_corpus(m.CORPUS_DIR)
    report, original, original_size = {}, m.COLLECTION_NAME, m.TARGET_CHUNK_SIZE
    for name, chunker in CONFIGS:
        chunks = [c for d in docs for c in chunker(d)]
        m.COLLECTION_NAME = f"mp3_exp_{name}"
        m.setup_collection(); m.ingest_chunks(chunks)
        per_q = {}
        for q, v in zip(questions, qvecs):
            pts = m.qdrant.query_points(collection_name=m.COLLECTION_NAME, query=v, limit=8, with_payload=True).points
            ranked = [(p.payload["section"], p.payload["source"], round(p.score, 3)) for p in pts]
            entry = {"top_score": ranked[0][2], "ranked": ranked}
            if q["id"] in gold:
                secs = [s for s, _, _ in ranked]
                ranks = [secs.index(g) + 1 if g in secs else None for g in gold[q["id"]]]
                entry["gold_ranks"] = ranks
                entry["all_gold@3"] = all(r is not None and r <= 3 for r in ranks)
                entry["all_gold@5"] = all(r is not None and r <= 5 for r in ranks)
            per_q[q["id"]] = entry
        report[name] = {"n_chunks": len(chunks),
                        "avg_chars": round(sum(len(c["text"]) for c in chunks) / len(chunks)),
                        "questions": per_q}
        m.qdrant.delete_collection(m.COLLECTION_NAME)
    m.COLLECTION_NAME, m.TARGET_CHUNK_SIZE = original, original_size

    ans_ids = [q["id"] for q in questions if q["id"] in gold]
    abs_ids = [q["id"] for q in questions if m._is_should_abstain(q)]
    lines = [f"Section-level retrieval by config ({len(ans_ids)} answerable, {len(abs_ids)} should-abstain;"
             f" eval set + probe set; k=3 and k=5 read from one top-8 ranking)", "",
             f"{'config':<12} {'chunks':>6} {'avg ch':>6} {'gold@3':>7} {'gold@5':>7} "
             f"{'min ans top':>11} {'max abst top':>12} {'gap':>6}"]
    for name, r in report.items():
        qs = r["questions"]
        g3 = sum(qs[i]["all_gold@3"] for i in ans_ids); g5 = sum(qs[i]["all_gold@5"] for i in ans_ids)
        lo = min(qs[i]["top_score"] for i in ans_ids); hi = max(qs[i]["top_score"] for i in abs_ids)
        lines.append(f"{name:<12} {r['n_chunks']:>6} {r['avg_chars']:>6} {g3:>4}/11 {g5:>4}/11 "
                     f"{lo:>11.3f} {hi:>12.3f} {lo - hi:>+6.3f}")
    lines += ["", "Gold-section rank per answerable question (None = not in top 8):"]
    lines.append(f"{'question':<32}" + "".join(f"{n:>13}" for n in report))
    for i in ans_ids:
        lines.append(f"{i:<32}" + "".join(f"{str(report[n]['questions'][i]['gold_ranks']):>13}" for n in report))
    lines += ["", "Top-1 score per should-abstain question:"]
    for i in abs_ids:
        lines.append(f"{i:<32}" + "".join(f"{report[n]['questions'][i]['top_score']:>13.3f}" for n in report))
    text = "\n".join(lines)
    print(text)
    out = ROOT / "results"; out.mkdir(exist_ok=True)
    (out / "retrieval_config_compare.txt").write_text(text + "\n")
    (out / "retrieval_config_compare.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
