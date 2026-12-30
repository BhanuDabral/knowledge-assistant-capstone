# Task success plan: rules, written before the paid runs

Written on 2026-12-30, after the labelling, the code and the offline tests, and before any run of the change or of the new
questions. The plan is ADR 0001 §30.1. Results are judged against these rules as written.

**Who did what:** Claude Code labelled the passages, built the change, and drafted the new questions and their ideal
answers. Bhanu asked for the work and reviews the labels, the answers and the result.

## Step 1: what the labels show

`data/passage_labels.json` names the chunks that hold each answer. Compared with the baseline runs (`wk11-live-1`,
`wk11-live-2`), using `python scripts/label_coverage.py --causes wk11-live-1,wk11-live-2`:

| Result | Questions |
|---|---|
| Works in both runs | 7: g001, g007, g009, g012, g013, g014, g015 |
| Not retrieved | 6: g006, g008, g010, g011, g016, g017 |
| Only partly retrieved | 4: g003, g004, g005, g018 |
| Retrieved, but answered wrongly | 1: g002 (succeeds in one of the two runs) |

10 of the 11 questions that do not always succeed are retrieval failures. In 7 of those 10 the missing chunk sits one or
two places away from a chunk that was retrieved.

## The one change

`PIPELINE_RAG_NEIGHBOURS=1,2`: each of the 3 passages is joined with the chunk before it and the two after it
(`src/rag/neighbours.py`). Everything else stays as in the baseline: dense search, k = 3, prompt v2, gpt-4o-mini,
`capstone_chunks_v2`, cache bypassed.

Seen before these rules were written (`python scripts/label_coverage.py`, no model calls):

| What the model is sent | Whole answer present | Tokens |
|---|---|---|
| 3 passages (today) | 7 of 18 | ~311 |
| 12 passages: a control with slightly more text | 10 of 18 | ~1,236 |
| **3 passages, 1 before + 2 after** | **14 of 18** | **~1,031** |

The window was chosen on these 18 questions, so the coverage figure is optimistic. That is what the new questions are for.

**Expected to improve:** g003, g004, g005, g010, g011, g017, g018. **Not expected to:** g006, g008, g016 (their answers are
further away). g018 may still fail: the PII step replaced "Bash" with [PERSON] in the stored text.

## Rules

| # | Rule | Data |
|---|---|---|
| T1 | At least **2 more questions** succeed (mean of 2 runs, from 8 to 10 of 20), or mean judge accuracy rises by **0.25** (from 2.50 to 2.75). And **at most 1** question that succeeds in both baseline runs fails in both new runs. | `nb-1`, `nb-2` against `wk11-live-1`, `wk11-live-2` |
| T2 | No harm: RAGAS faithfulness on the 18 answerable questions at least baseline − 0.05; the eval gate passes for both runs; g019 and g020 state no invented figure or company (read by hand); cost ≤ $0.01 per query and p95 < 10 s (the M1 targets). | the same runs |
| T3 | Judge accuracy **≥ 3.0 on the golden set** (mean of 2 runs) **and on the new questions** (one run). | `nb-1`, `nb-2`, `holdout-new` |

- **T1 and T2 pass:** the change is kept and becomes the default. If either fails, it stays off.
- **T3 passes:** the plan in §30.1 is met. If T3 fails, the change can still be kept under T1 and T2, but the 3.0 target
  stays open and is reported as not met.
- The new questions (`data/holdout_set.jsonl`) also run **once on the old version** (`holdout-old`). They were drafted from
  clear passages and may be easier than the golden set, so a score of 3.0 alone would not show that the change helped.
- No setting is changed after `holdout-new`. Another attempt needs new questions.
- Order: `nb` runs, then T1. If T1 fails I stop there. If it passes: RAGAS, then the new questions.

## Spend plan

| Step | Estimate |
|---|---|
| `nb-1`, `nb-2`: answers and judge | $0.15 |
| `nb-1`, `nb-2`: RAGAS (only if T1 passes) | $1.30 |
| `holdout-new`, `holdout-old`: answers and judge, no RAGAS | $0.15 |
| **Total** | **about $1.60; I stop and ask at $2.00** |

## Added after the runs: the label review (2026-12-30)

The text above is unchanged. Bhanu then reviewed the labels and corrected two: for g005 and g008 one passage is enough, and the search had
already returned one. With the corrected labels:

- Step 1: 8 of the 11 questions are retrieval failures, and 3 are answered wrongly with the passage present (g002, g005, g008). In 6
  of the 8 the missing chunk is one or two places away.
- Whole answer present: 9 of 18 today, 12 with 12 passages, 15 with 1 before + 2 after. The order is the same.
- The rules use task success and judge accuracy, not the labels, so T1, T2 and T3 are not affected.
