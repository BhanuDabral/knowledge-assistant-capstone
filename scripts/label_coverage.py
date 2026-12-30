"""scripts/label_coverage.py — does the search return every chunk an answer needs? (task success plan, steps 1 and 2)

Uses the chunk labels in data/passage_labels.json, the local index and the 18 answerable golden questions. A question is
covered when one complete label set is inside what the model would be sent. No LLM calls and no judge.

    python scripts/label_coverage.py                       # today, more passages, and neighbours, side by side
    python scripts/label_coverage.py --causes wk11-live-1,wk11-live-2      # sort each question by what went wrong

Question vectors come from a semantic-cache file if one holds them; otherwise the questions are embedded (about $0.00001).
It never reads data/holdout_set.jsonl: choosing settings on the holdout would spoil it.
"""
import argparse
import asyncio
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.eval.golden import load_golden
from src.rag.naive_rag import EMBED_MODEL, embed_texts, load_index
from src.rag.neighbours import add_neighbours

INDEX = ROOT / "data" / "index" / "v2-sentence-meta"
OPTIONS = [("3 passages (today)", 3, 0, 0), ("5 passages", 5, 0, 0), ("12 passages", 12, 0, 0),
           ("3 passages, 1 before + 1 after", 3, 1, 1), ("3 passages, 0 before + 2 after", 3, 0, 2),
           ("3 passages, 1 before + 2 after", 3, 1, 2), ("3 passages, 2 before + 2 after", 3, 2, 2)]


def covered(sets: list[list[str]], got: set[str]) -> str:
    """'all' = one label set is complete, 'part' = only some of a set, 'none'."""
    if any(set(s) <= got for s in sets):
        return "all"
    return "part" if any(set(s) & got for s in sets) else "none"


def sent_ids(hits: list[dict]) -> set[str]:
    return {h["chunk_id"] for h in hits} | {n for h in hits for n in h.get("neighbours", [])}


def cause(sets: list[list[str]], got: set[str], wins: int, runs: int) -> str:
    if wins == runs:
        return "works"
    return {"all": "retrieved, but answered wrongly", "part": "only partly retrieved", "none": "not retrieved"}[covered(sets, got)]


def question_vectors(questions: list[str]) -> np.ndarray:
    for db in sorted((ROOT / "data").glob("cache*.db")):
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            have = dict(con.execute("SELECT question, embedding_blob FROM query_cache"))
        except sqlite3.Error:
            have = {}
        finally:
            con.close()
        if all(q in have for q in questions):
            return np.array([np.frombuffer(have[q], np.float32) for q in questions])
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    from src.pipeline.settings import Settings
    return asyncio.run(embed_texts(questions, Settings(), EMBED_MODEL))[0]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--causes", help="comma-separated /ask run labels: print one line per question instead")
    args = p.parse_args(argv)
    labels = {g: v["any_of"] for g, v in json.loads((ROOT / "data/passage_labels.json").read_text())["labels"].items()}
    if args.causes:
        runs = [{r["id"]: r for r in json.loads((ROOT / f"data/eval_rows/{n}.json").read_text())["rows"]}
                for n in args.causes.split(",")]
        tally = Counter()
        print("| Question | Succeeds | Result |\n|---|---|---|")
        for g, sets in labels.items():
            wins = sum(bool(r[g]["task_success"]) for r in runs)
            got = set(runs[0][g]["retrieved"]) | set(runs[0][g].get("neighbours") or [])
            c = cause(sets, got, wins, len(runs))
            tally[c] += 1
            print(f"| {g} | {wins} of {len(runs)} | {c} |")
        print("\n" + " · ".join(f"{k}: {v}" for k, v in tally.most_common()))
        return 0
    index = load_index(INDEX)
    entries = [e for e in load_golden(ROOT / "data/golden_set.jsonl") if e.id in labels]
    vecs = question_vectors([e.question for e in entries])
    print("| What the model is sent | Whole answer present | Tokens per question | Missing |\n|---|---|---|---|")
    for name, k, before, after in OPTIONS:
        miss, chars = [], 0
        for e, v in zip(entries, vecs):
            hits = add_neighbours(index.search(v, k), index, before, after)
            chars += sum(len(h["text"]) for h in hits)
            if covered(labels[e.id], sent_ids(hits)) != "all":
                miss.append(e.id)
        print(f"| {name} | {len(entries) - len(miss)} of {len(entries)} | ~{chars / 4 / len(entries):.0f} | {', '.join(miss)} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
