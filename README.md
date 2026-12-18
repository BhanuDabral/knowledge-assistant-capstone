# MP3 · Grounded Q&A — a cited, abstaining, measured assistant

A retrieval-augmented assistant over five Sherlock Holmes story summaries that **cites** every answer with
`[n]` markers checked against the retrieved excerpts, **abstains** ("I don't know based on the provided
documents") when the documents don't support an answer, and **measures** both with a small evaluation
harness. It is built on OpenAI + Qdrant only (no frameworks) and extends my MP2 Mini-RAG.

| | |
|---|---|
| Corpus | 5 story summaries in `corpus/` (as shipped with MP3) |
| Chunks | 59 section-bounded chunks, ≤ 800 characters, 80-character overlap within a section |
| Retrieval | `text-embedding-3-small`, cosine, Qdrant `mp3_sherlock`, top-k 5 |
| Answers | `gpt-4o-mini`, temperature 0, cite-every-claim prompt |
| Abstention | score gate at `RETRIEVAL_THRESHOLD` 0.35 (tuned) + prompt fallback |

## Result — `python mp3_grounded_qa.py eval` (`mp3_eval.txt`)

| Metric | Value | Over |
|---|---|---|
| Retrieval hit rate | 1.0 | 6 answerable |
| Grounded & cited rate (KPI) | 1.0 | 6 answerable |
| Abstention accuracy | 1.0 | 3 should-abstain |
| Hallucination rate (KPI) | 0.0 | 3 should-abstain |

The table was identical in three runs. The starter pipeline (500-character chunks, top-3) scored grounded
**0.50** on the predefined set: its answer sections ranked 4th–8th (see `mp3_reflection.md`).

## Files

| File | What it is |
|---|---|
| `mp3_grounded_qa.py` | The assistant: pipeline, the four MP3 functions, `ask` / `eval` / `sweep` / `selftest` |
| `mp3_eval.txt` | Output of `python mp3_grounded_qa.py eval` (graded artifact) |
| `data/predefined_questions.jsonl` | 4 answerable + 2 should-abstain questions (supplied) |
| `data/learner_questions.jsonl` | My 3: multi-hop goose trail (03), photo hiding place (05), Hound of the Baskervilles (abstain) |
| `data/threshold_probe.jsonl` | 10 extra questions (5 paraphrases, 5 near-misses) used for the sweep and the chunking choice |
| `mp3_reflection.md` | Reflection, including the threshold sweep (Step 7) |
| `mp3_demo_transcript.txt` · `mp3_demo_script.md` | Reference demo run and the 2–3 minute recording script |
| `results/threshold_sweep.txt` | Step 7: 13 thresholds × eval + probe sets, with a score strip |
| `results/retrieval_config_compare.txt` | Which chunking / top-k puts the answer *section* in front of the model |
| `results/eval_details_*.json` | Every eval run's answers, excerpts and scores (baseline, intermediate, final ×3) |
| `experiments/` | `compare_retrieval.py` (chunking/top-k), `demo_run.py` (demo transcript) |
| `tests/test_mp3_logic.py` | 15 offline edge-case tests (stdlib `unittest`) |

## Setup

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt      # openai, qdrant-client<1.16, python-dotenv — nothing new vs MP2
cp .env.example .env                 # fill in OPENAI_API_KEY, QDRANT_URL, QDRANT_API_KEY (keep 'export')
source .env
```

`.env` is git-ignored: never commit it. Qdrant Cloud free-tier clusters are suspended when idle; resume
the cluster at cloud.qdrant.io if a command fails to connect. A client/server version `UserWarning` on stderr
is harmless.

## Run

```bash
python mp3_grounded_qa.py selftest   # offline: all four functions (no keys needed)
python -m unittest discover -s tests # offline: 15 edge cases
python mp3_grounded_qa.py ingest     # once: 5 docs → 59 chunks → Qdrant
python mp3_grounded_qa.py ask        # interactive; empty line exits
python mp3_grounded_qa.py eval > mp3_eval.txt
python mp3_grounded_qa.py sweep      # Step 7 threshold sweep (≈ 19 chat calls)
```

Overrides as environment variables: `RETRIEVAL_THRESHOLD` (default 0.35), `TOP_K` (default 5),
`EVAL_LABEL` (name of the details file). Total OpenAI spend for everything in `results/` was well under $0.10.

## How it works

1. **`format_context`** numbers the retrieved chunks `[1]…[k]` as `[n] (from "<title>" — <section>)` and
   returns a parallel `sources` list, so `[n]` always maps to `sources[n-1]`.
2. **`validate_citations`** parses `[n]` and grouped `[1, 2]` markers. A number outside `1..k` is a
   fabricated citation; an answer counts as cited only if it has at least one valid marker.
3. **`should_abstain`** refuses when there are no chunks or the *highest* score is below the threshold.
   `answer()` also treats a model reply containing the abstain sentence as a refusal, and records which layer
   refused (`score_gate` or `model`).
4. **`evaluate`** runs the question set and computes the four rates. A question is should-abstain if it is
   flagged or has no `expected_source`. "Grounded" means: answered, at least one valid marker, no fabricated
   marker, and the expected story among the cited sources.

**Threshold 0.35, measured:** out-of-domain questions top out at 0.20 and the lowest answerable question
scores 0.514, so 0.35 sits mid-gap. In-domain questions the corpus cannot answer (Moriarty 0.48,
"How did Holmes meet Watson?" 0.64) overlap the answerable range: no threshold separates them, so the
prompt is the defence there. Details in `results/threshold_sweep.txt` and `mp3_reflection.md`.

## Changes to the supplied starter

- Chunker: the overlap no longer crosses a section header (it glued the previous section's tail, cut
  mid-word, onto the next section). Chunk size 500 → 800 and top-k 3 → 5, picked by
  `experiments/compare_retrieval.py` (gold answer section in top-k: 7/11 → 11/11).
- Qdrant: `search` / `recreate_collection` → `query_points` / `create_collection` (`search` is gone in
  qdrant-client 1.16).
- `answer()` returns `abstain_reason`, retrieved sections and the prompt context. `eval` adds a header line
  and saves details. `sweep` is new (Step 7).

## Limits

Nine graded questions saturate the table. The hit rate checks the story, not the section. "Grounded" checks
citations, not whether the cited excerpt supports the claim (`mp3_reflection.md` shows a wrong answer that
scored grounded). In-domain refusals depend on the model following the prompt.
