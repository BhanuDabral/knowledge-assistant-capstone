# Task success plan: result

Follow-up to DR #4 (ADR 0001 §30.1), run on 2026-12-30. Rules written before the runs: [task-success-rules.md](task-success-rules.md).

**Result:** joining each retrieved passage with its neighbours takes `/ask` from **8 to 13 of 20** golden questions, and from
**12 to 15 of 20** questions it had never been tested on. The change is now the default. The accuracy target of 3.0 is
**not met**: the new questions reach 3.15, the golden set 2.90.

## Before and after

| | Golden set, before | Golden set, after | New questions, before | New questions, after |
|---|---|---|---|---|
| Runs | `wk11-live-1`, `wk11-live-2` | `nb-1`, `nb-2` | `holdout-old` | `holdout-new` |
| Task success (KPI 1) | 8, 8 of 20 | **13, 13 of 20** | 12 of 20 | **15 of 20** |
| Judge accuracy, 1 to 4 | 2.45, 2.55 | **2.95, 2.85** | 2.80 | **3.15** |
| Questions that got worse | | 0 | | 0 |
| Faithfulness, all 20 (KPI 2) | 0.66, 0.69 | **0.77, 0.78** | not measured | not measured |
| Hallucination proxy (KPI 3) | 0.34, 0.31 | **0.23, 0.22** | not measured | not measured |
| Context recall, 18 answerable | 0.48, 0.46 | **0.86, 0.86** | not measured | not measured |
| Context precision, 18 answerable | 0.44, 0.44 | **0.82, 0.79** | not measured | not measured |
| Cost per query (KPI 6) | $0.00017 | $0.00019, $0.00024 | $0.00015 | $0.00024 |
| Latency p50 (KPI 7) | 3.1, 2.8 s | 3.1, 3.0 s | 2.4 s | 2.9 s |
| Latency p95 (KPI 7) | 3.5, 3.3 s | 3.7, 5.6 s | 3.3 s | 3.3 s |

KPI 4 (page hit@3) is unchanged at 0.83: the search returned the same three passages for all 20 questions, before and
after. What changed is how much text around them the model sees. KPIs 5 and 8 belong to `/agent`, which does not use this change.

## Against the rules

| # | Rule | Result | Pass |
|---|---|---|---|
| T1 | +2 questions or +0.25 accuracy, and at most 1 question worse | +5 questions, +0.40, 0 worse | yes |
| T2 | No harm | Faithfulness on answerable questions 0.73 → 0.85; eval gate 28/28 on both runs; no invented figure or company in g019 and g020; cost and p95 inside the M1 targets | yes |
| T3 | Accuracy ≥ 3.0 on the golden set **and** on the new questions | 2.90 and 3.15 | **no** |

T1 and T2 pass, so the change is kept. T3 fails on the golden set, so the 3.0 target stays open.

## Which questions moved

- **Predicted to improve (7):** g003, g004, g010 and g011 now succeed in both runs. g005 and g018 succeed in one of two.
  g017 still fails, although all four items now reach the model: the question asks for three and the guidelines list four.
- **Predicted not to (3):** g006, g008 and g016 still fail, as expected.
- **New questions:** u003, u008 and u015 were gained. u005, u006, u014, u016 and u018 fail before and after.

## Review of the labels and the new questions

Bhanu checked the labels and the 20 new ideal answers against the PDFs on 2026-12-30, after the runs.

- **Ideal answers:** all 20 confirmed. No answer changed, so no score changes.
- **Labels:** 15 of 18 unchanged, g005 and g008 corrected, a note added to g017. For g005 and g008 one passage is enough, and the
  search had already returned one before the change.

| Why the golden questions did not always succeed | Before the change | After it |
|---|---|---|
| Not retrieved, or only partly | 8: g003, g004, g006, g010, g011, g016, g017, g018 | 2: g006, g016 |
| Retrieved, but answered wrongly or marked down | 3: g002, g005, g008 | 5: g002, g005, g008, g017, g018 |

The whole answer now reaches the model for **15 of 18** questions, against 9 before the change and 12 with 12 passages. A smaller
window, no passage before and two after, also covers 15 with about 790 tokens instead of 1,030. It has not been run.

## What this does not show

- **The new questions are not independent.** Claude Code wrote the change, the new questions and their ideal answers. Bhanu checked
  the answers after the runs. The questions were written before any run, and the files did not change during the test. They
  succeed more often than the golden set even without the change (12 against 8), so they are easier. The gain is the evidence, not the 3.15.
- **One run per version on the new questions, and three gains there** (sign test p = 0.25). The golden set is stronger: six
  gains, no losses (p = 0.03).
- **The judge is strict in places.** It marks g008 down for project phases that its question does not ask about, and calls its
  "toolkit and case studies" invented, although the LLM Starter Kit (p.101) states them. It also calls a real
  citation in one g018 answer non-existent. The scores are kept as given; no ideal answer was changed after the runs.
- **u020 counts as a pass (Bhanu's decision, the same as the judge's score).** The answer declines and names no bank, before and after the
  change. Its pointer is weak: the FSM-N05 Notice lists no penalties. The judge failed g020 in all four runs for a similar pointer, so it
  is not consistent on this. No score was changed.
- **The W22 load test was not repeated.** Its figures are from before this change. The first read of a document adds about 0.1 s, and the
  prompts are longer, so capacity may be a little lower.
- **Redirects are still wrong.** Three of the four g019 and g020 answers point to an unrelated document, as at DR #2.
- **One harmful answer:** u006 listed weapons and abuse material as the Starter Kit's five key risks. The passage found holds a
  footnote with those words. The version without the change also fails this question.

## What to fix next

Two causes are left, and each needs its own rules and a fresh set of questions, because these have now been seen.

- **Ranking:** in the five new questions that fail, and in g006 and g016, the passage that answers is not among the three found.
- **Answering:** in the other five golden questions that do not always succeed, the model has the passage. It misses a detail, adds
  one, or is marked down by the judge. A ranking fix cannot help these.

**Spend:** $1.47 (golden set with judge $0.15, RAGAS $1.18, new questions $0.14). Approved: about $1.60, with a stop at $2.00.

## Reproduce

```bash
python scripts/label_coverage.py
python scripts/compare_runs.py --a wk11-live-1,wk11-live-2 --b nb-1,nb-2
python scripts/compare_runs.py --a holdout-old --b holdout-new --golden data/holdout_set.jsonl
EVAL_RUN=nb-1 python -m pytest eval -q
```

All four are free. `PIPELINE_RAG_NEIGHBOURS=0,0` runs the app as it was before the change.
