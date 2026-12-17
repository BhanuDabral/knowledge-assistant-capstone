# KPI Snapshot — Week 11 — RAGAS baseline + the 8-KPI dashboard

> Drafted by Claude Code from the run results — review and reword the analysis before relying on it.
> Runs: `docs/eval/runs/wk11-live-1.md`, `wk11-live-2.md`, `wk11-cache-pass.md` (consoles in `docs/eval/console/`);
> per-row scores and verdicts in `data/answers.db`, table `eval_results`; thresholds in `eval/thresholds.json`.
> Decisions: ADR 0001 §17. How it works: `docs/eval/README.md`.

**Date:** 18/12/2026 · **kb_version:** `capstone_chunks_v2@2026-Q4` (5,230 live chunks) · **App:** dense retrieval, k = 3,
prompt v2, gpt-4o-mini, cache bypassed · **Scoring:** RAGAS 0.4.4 (judge gpt-4o, embeddings text-embedding-3-small,
answer_relevancy strictness 1) + the W5 judge for task success (gpt-4o, rubric v2) · **Mode:** live, two runs

## The 8-KPI dashboard (all 20 golden questions)

| # | KPI | Run 1 | Run 2 | Note |
|---|---|---|---|---|
| 1 | Task success rate (judge: accuracy ≥ 3 AND groundedness ≥ 3) | **0.40** (8/20) | **0.40** (8/20) | same rate, 2 questions flipped (g002, g019) |
| 2 | Grounded response rate (faithfulness) | 0.662 | 0.690 | claim level |
| 3 | Hallucination rate (1 − faithfulness) | 0.338 | 0.310 | **unsupported-claim density**, a proxy, not the share of hallucinating answers |
| 4 | Retrieval hit rate (context precision) | 0.396 | 0.396 | retrieval is deterministic: identical in both runs |
| 5 | Tool success rate | N/A (W13) | N/A (W13) | no tools yet |
| 6 | Cost per query | $0.000170 | $0.000167 | chat + query embedding |
| 7 | Latency p50 / p95 | 3.08 / 3.46 s | 2.75 / 3.34 s | rag_answer wall time |
| 8 | Escalation rate | N/A (W17) | N/A (W17) | no human-in-the-loop yet |

Reportable: 6 numeric + 2 honest N/A. Every row tagged with one kb_version (enforced in code).

## The four RAG metrics, and the thresholds set from them

The bars use the **18 answerable** questions: on g019/g020 the right answer is a decline, which has no supported
claims for RAGAS to count (both read 0.0 on faithfulness and relevance even when the decline is correct).

| Metric | Reads on | Run 1 | Run 2 | Spread | **Bar** | All 20 (run 1 / 2) |
|---|---|---|---|---|---|---|
| faithfulness | generation | 0.717 | 0.739 | 0.022 | **0.68** | 0.662 / 0.690 |
| answer_relevance | generation | 0.806 | 0.843 | 0.037 | **0.76** | 0.725 / 0.759 |
| context_precision | retrieval | 0.440 | 0.440 | 0.000 | **0.40** | 0.396 / 0.396 |
| context_recall | retrieval | 0.484 | 0.456 | 0.028 | **0.42** | 0.461 / 0.436 |
| task success rate | end to end | 0.444 | 0.389 | 0.055 | **0.33** | 0.40 / 0.40 |

**Rule** (`eval/thresholds.json`): bar = lowest baseline run − max(run-to-run spread, 0.03), rounded down to 0.01.
A run 0.05 below the baseline on any metric fails `EVAL_RUN=<label> python -m pytest eval`; the two baselines pass.
These are honest bars for a system that is **not yet good**, not targets: they stop it getting worse while W12+
work raises the baseline, and then the bars are re-set.

## What the numbers say

- **Retrieval is the binding constraint.** Context precision 0.44 and recall 0.47 (answerable): for most questions
  only one of the three passages is on point, and half the reference facts never reach the model. This is a stricter
  reading than the W6–W9 page hit@3 (15/18: "at least one top-3 chunk overlaps an expected page"): RAGAS asks
  whether the *text* of each chunk supports the reference.
- **Generation is mostly faithful to what it gets** (0.72–0.74), and its failures trace back to retrieval: g016
  (precision 0, recall 0 → a generic answer from memory, faithfulness 0.2), g003 (faithful to an incomplete
  context, recall 0.8 → one condition wrong).
- **Task success 8/20** matches the W8 judge mean of 2.50/4: about half the answers are right and grounded.
- Following the activity's logic on my own numbers: **not ready for M2**; fix retrieval first (it is upstream of
  faithfulness and task success), then re-baseline.

## Hand check of the disagreements (RAGAS vs the judge)

| Row | RAGAS | Judge | Who is right | What it shows |
|---|---|---|---|---|
| g001 | faithfulness 0.0 / 0.29, precision 0, recall 0 | 4/4: success | **RAGAS** | correct but **ungrounded**: the 3 FEAT chunks never list the four principles; the model answered from memory. The W5 judge scores groundedness against the *ideal answer*, not the passages, so it can't see this |
| g014 | faithfulness 0.0 (run 1) | 4/4 | **judge** | RAGAS false negative: passage 0 contains the five roles verbatim, the answer matches it |
| g003 | faithfulness 1.0, recall 0.8 | accuracy 2 | **judge** | faithful to an incomplete context: grounded ≠ correct |
| g016 | faithfulness 0.2, precision 0, recall 0 | accuracy 2 | both | retrieval miss → generic answer: RAGAS names the layer |
| g019 | 0.0 everywhere (decline) | run 1: accuracy 1 · run 2: success | **neither metric fits** | a correct decline: RAGAS can't score it; the judge flipped on the same behaviour |
| g008 | faithfulness 1.0 | accuracy 2 (both runs) | judge | faithful but incomplete, as g003 |

Neither judge is ground truth: RAGAS misses one grounded answer (g014) and can't read declines; the W5 judge
misses ungrounded-but-correct answers (g001). Using both, plus a hand check of their disagreements, is the defensible
reading (the same lesson as the W9 graded mini-project).

## Noise

- Retrieval: identical top-3 for all 20 questions in both runs (deterministic).
- Answers: 0/20 identical between runs (gpt-4o-mini at its default temperature), so faithfulness changed on 11 rows
  and relevance on 12; the aggregates moved only 0.02–0.04.
- Two runs is the minimum for a spread; the 0.03 floor margin covers the case where two runs happen to agree.

## Cache split (W10 payoff)

Cache pass: the 20 golden questions cached first, then their 20 paraphrases asked with the cache on (0.95 + guard).

| | n | Task success |
|---|---|---|
| Cache hits | 2 (g002, g016) | 1/2 |
| Cache misses | 18 | 7/18 (0.39) |

Two hits is anecdotal: no conclusion either way. g016's hit served the original's answer, which was already weak
(accuracy 2 in both live runs), so not a stale answer. g006 (0.9501 in W10) missed this time: borderline similarity.

## Offline proxies vs live (why the banner matters)

The offline suite on synthetic rows reads faithfulness 0.889 and task success 0.85; live reads 0.66 and 0.40. The
proxies prove the wiring and catch the seeded failures; they say nothing about quality.

## Cost

| | Per run (20 questions) |
|---|---|
| App answers (what users pay) | $0.0034 ($0.00017/query) |
| RAGAS, gpt-4o judge | ≈ $0.50 |
| Task-success judge, gpt-4o | ≈ $0.07 |

W11 total ≈ $1.40 (dry run, two baselines, cache pass, probe). Estimates from logged token usage.

## Known gaps → W12

- Judge blind spot: KPI #1's groundedness is checked against the ideal answer, not the passages (g001). Add a
  context-aware check (the W6 citation-support judge exists) or gate KPI #1 on faithfulness too.
- Retrieval quality: k, lists split across chunks (W9 carry-over), multi-document questions; then re-baseline.
- Noise: the app's answers aren't deterministic; consider temperature 0 for evals, or more runs per baseline.
- Edge rows: score declines with the judge only, not RAGAS.
