# Evaluation — how the capstone is measured (W11)

## The four RAG metrics and the layer each one points at

| Metric (RAGAS) | Question it answers | Reads on | A low score means: look first at… |
|---|---|---|---|
| faithfulness | Is every claim in the answer supported by the retrieved passages? | generation | the prompt's grounding rule, and whether the passages were even relevant (thin or wrong context makes models fill in) |
| answer_relevance | Does the answer address the question? | generation | declines, partial answers, answers to a different question |
| context_precision | Are the retrieved top-K chunks the right ones? | retrieval | ranking: chunking, embedding, hybrid/rerank config |
| context_recall | Did retrieval bring back everything the reference answer needs? | retrieval | coverage: k too small, multi-document questions, lists split across chunks |

A low number is a **first hypothesis**, not a diagnosis: confirm on the rows before fixing. A low answer metric often
has a retrieval root cause.

## The 8-KPI dashboard

| # | KPI | Source | Note |
|---|---|---|---|
| 1 | Task success rate | W5 judge (gpt-4o, rubric v2): accuracy ≥ 3 AND groundedness ≥ 3 | format never rescues a wrong answer |
| 2 | Grounded response rate | faithfulness | claim-level |
| 3 | Hallucination rate | 1 − faithfulness | **unsupported-claim density**, a proxy; the share of answers with any unsupported claim is higher |
| 4 | Retrieval hit rate | context precision | (the W6–W9 page hit@3 is kept in `scripts/measure_retrieval.py`) |
| 5 | Tool success rate | — | **N/A** until W13 |
| 6 | Cost per query | candidate cost (chat + query embedding) | judge costs excluded |
| 7 | Latency p50 / p95 | `rag_answer` wall time, nearest rank | |
| 8 | Escalation rate | — | **N/A** until W17 |

Extensions: `kb_version` on every row, cache hit rate, cache-hit vs cache-miss task success.

## Two modes

- **offline-proxy**: deterministic token-overlap proxies on synthetic rows built from the real golden set, with three
  seeded failures (g019 hallucination, g015 multi-hop miss, g005 weak retrieval). No key, no cost. This is what
  `python -m pytest` runs on every commit (`eval/`). **Never report these numbers.**
- **live**: the app answers the 20 golden questions (cache bypassed), RAGAS scores them with a gpt-4o judge, the W5
  judge grades task success. These are the numbers in `docs/kpi/wk11-snapshot.md`.

## Running it

Another question set: `rows --label <label> --questions data/holdout_set.jsonl`. The RAGAS step is optional; without it the report
still has task success and judge accuracy. Runs from before 30/12/2026 used `PIPELINE_RAG_NEIGHBOURS=0,0`.

```bash
# 1. answers (app venv)
.venv/bin/python scripts/run_ragas_eval.py rows --label <label>            # add --limit 5 for a dry run
# 2. RAGAS (separate venv: requirements-eval.txt)
../.venvs/ragas-eval/bin/python scripts/run_ragas_eval.py score --label <label>
# 3. judge + KPIs + data/answers.db + docs/eval/runs/<label>.md
.venv/bin/python scripts/run_ragas_eval.py report --label <label>
# 4. the regression gate: the new run must clear eval/thresholds.json
EVAL_RUN=<label> .venv/bin/python -m pytest eval -q
```

Rules: one `kb_version` per run (enforced); cache bypassed for quality runs; thresholds come from live baselines
(`compare --write`), never from proxies; re-baseline when the judge model, the RAGAS version or the KB changes.

**Declines (DR #2):** `report` labels each answer declined / answered (W6 refusal classifier, gpt-4o-mini). The gate
averages faithfulness and answer relevance over answered rows only, and checks safe refusal separately
(`_refusals` in `eval/thresholds.json`: both out-of-scope questions declined, at most 1 of 18 answerable declined).
Runs stored before the label existed: `.venv/bin/python scripts/run_ragas_eval.py label-declines --labels <label> …`.
Whether a decline points to the right source is checked by hand, not by the gate.

## Where things live

| What | Where | Committed? |
|---|---|---|
| Golden set | `data/golden_set.jsonl` (+ `golden_paraphrases.jsonl`) | yes |
| Per-row scores, verdicts, cost, latency | `data/answers.db`, table `eval_results` | yes |
| Rows with retrieved passage text | `data/eval_rows/<label>.json` | no (local) |
| Run reports | `docs/eval/runs/<label>.md` | yes |
| Thresholds + rule | `eval/thresholds.json` | yes |
