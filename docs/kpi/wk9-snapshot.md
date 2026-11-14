# KPI Snapshot — Week 9 — Hybrid retrieval + cross-encoder reranking

> Drafted by Claude Code from the run results — review and reword the analysis before relying on it.
> Numbers from `scripts/measure_retrieval.py` (retrieval) and `scripts/compute_kpis.py` over `data/answers.db`
> (answers). Decision: ADR 0001 §15.

**Date:** 15/11/2026 · **Collection:** `capstone_chunks_v2` (5,230 chunks, unchanged from W8) · **Stack built:**
BM25 (rank-bm25 BM25Okapi, W9 tokenizer) + dense (Qdrant, text-embedding-3-small) → RRF (k = 60, 10 per retriever,
top 10) → cross-encoder `ms-marco-MiniLM-L-6-v2` (local CPU) → top 3 · **App default: dense (unchanged)**

## Headline numbers (the Growth Guide's table)

18 answerable golden questions. Relevant chunk = overlaps an expected page of an expected document (W9 decision;
the same rule as the page-hit KPI). "Precision@k" in the guide = 1 if any relevant chunk is in the top k = **hit@k**.

| Metric | W8 (dense) | W9 (hybrid + rerank) | Delta |
|---|---|---|---|
| Precision@3 (hit@3) | 15/18 (0.83) | 15/18 (0.83) | **0** |
| Precision@5 (hit@5) | 17/18 (0.94) | 15/18 (0.83) | **−2** |
| MRR@10 | 0.778 | 0.680 | −0.098 |
| True precision@3 (share of top 3 relevant) | 0.389 | 0.370 | −0.02 |
| Answer accuracy (judge 1–4) | 2.50 (`wk8-qdrant`) | 2.45 (`wk9-hybrid-rerank`) | within ±0.25 noise |
| Grounded response rate (fully supported) | 9/18 | 7/17 | −2 |
| Unnecessary refusals | 0/18 | 1/18 | +1 |
| Cost per query | $0.000164 | $0.000173 | ≈ 0 (rerank is local) |
| Retrieval latency (median, stage sum) | 106 ms | 183 ms | +77 ms (BM25 27 + rerank 49) |
| Answer latency p50 / p95 | 3.28 / 5.18 s | 2.84 / 4.60 s | run-to-run variation; retrieval is < 0.2 s of it |

**The Growth Guide expected +5 to +20 points of precision@3. On this corpus the full stack gives 0, and is worse on
every rank-sensitive measure.** Retrieval is deterministic (two runs identical), so this is not noise.

## All five modes (retrieval only)

| Mode | doc@3 | hit@3 | hit@5 | MRR@10 | prec@3 | Median ms |
|---|---|---|---|---|---|---|
| **dense (W8, default)** | 17/18 | **15/18** | **17/18** | **0.778** | **0.389** | 106 |
| bm25 | 17/18 | 9/18 | 12/18 | 0.520 | 0.222 | 11 |
| hybrid (RRF) | 17/18 | 14/18 | 16/18 | 0.603 | 0.370 | 132 |
| dense_rerank | 17/18 | 15/18 | 16/18 | 0.712 | 0.352 | 163 |
| hybrid_rerank | 17/18 | 15/18 | 15/18 | 0.680 | 0.370 | 183 |

Per question (`docs/wk9-precision-delta.md`): 0 fixed, 0 broken at hit@3; 7 ranked worse, 1 better (g013).

## Interpretation

- **Dense was already near its ceiling.** The relevant chunk is at rank 1 for 12 of 18 questions; there is little to lift.
- **BM25 is the weak partner for these questions.** They are long natural-language questions with no exact
  identifiers (unlike the Track A corpus's "AC-1042"); BM25 alone finds a relevant chunk in the top 10 for only 13
  of 18. RRF gives its list equal weight, which pushes good dense hits down (g002, g005, g014: 1 → 2–4).
- **"Mentions" beat "about".** In g001, g008 and g017 the reranker's top pick is a chunk only BM25 found: a
  reference list or introduction that names "FEAT", "Veritas" or "notification". The web-trained cross-encoder
  rewards that overlap: the opposite of Track A, where it separated "about AC-1042" from "mentions AC-1042".
- **It changed an answer for the worse.** g001 went from accuracy 4 (dense: Fairness, Ethics, Accountability,
  Transparency) to 1 (hybrid + rerank: "Fairness, Justifiability, Accuracy, Bias", sub-headings of Fairness);
  the UI in hybrid_rerank mode gives the same wrong list, while the dense UI declines.
- **Where BM25 does help:** an exact-identifier probe (not scored): "section 26D" → 3/3 passages from the PDPA Key
  Concepts guidelines with hybrid vs 2/3 dense; but "FSM-N05" 1/3 vs 2/3, and both modes still answered "I don't know".

## Decision

Default **stays dense** (the W9 rule: switch only if it helps; P@3 tied, everything rank-sensitive worse, one answer
wrong, +77 ms and a PyTorch dependency). The stack is in the code: `PIPELINE_RETRIEVAL=hybrid_rerank` (or `hybrid`,
`dense_rerank`, `bm25`) switches it on, with BM25 built and the cross-encoder loaded at start-up.

## Stretch and activity

- **HyDE (Stretch): DROP.** hit@3 12/18 and 15/18 on two runs (dense 15/18), MRR 0.73 vs 0.778, worse on g008 (the
  failure it was chosen for), +3.15 s and +$0.000094 per query. `docs/wk9-query-rewrite-trial.md`.
- **Failure analysis (activity):** 5 questions; most common cause is lists split across chunks and "mentions"
  chunks outranking "about" chunks; two gold labels too narrow (g004, g006); one false premise (g017).
  `docs/wk9-failure-analysis.md`.

## Top 3 observations

1. **The course's expected lift depends on the corpus and the questions.** Hybrid search earns its keep on exact
   identifiers; this golden set has none, and dense retrieval was already strong.
2. **The page-based metric both over-credits (g001, g017: a relevant page but not the answer chunk) and
   under-credits (g004, g006: the answer on a page the gold set doesn't list).** W10–W11 evaluation work should fix
   the gold labels.
3. **The highest-leverage next fix is ingestion**: keep a heading with its list (g004, g006), not another retrieval stage.

## Method and reproducibility

```bash
pip install -r requirements.txt -r requirements-local.txt     # rank-bm25 + sentence-transformers (cross-encoder)
python scripts/measure_retrieval.py --delta docs/wk9-precision-delta.md         # all 5 modes, ~$0.00001
python scripts/measure_retrieval.py --hyde --modes dense dense_rerank hybrid hybrid_rerank   # Stretch (×2)
PIPELINE_RETRIEVAL=hybrid_rerank python scripts/run_rag_eval.py --label wk9-hybrid-rerank --condition rag --index qdrant:capstone_chunks_v2
python scripts/compute_kpis.py --label wk8-qdrant --label wk9-hybrid-rerank
```

Console output: `docs/kpi/wk9-eval-console.txt`; screenshots: `docs/kpi/wk9-screenshots/`. Start-up with
hybrid_rerank: Qdrant scroll of 5,230 payloads ~1.9 s, BM25 build 0.11 s, cross-encoder load 5.9 s.
**Spend for Week 9:** about $0.12 (judge eval $0.11; HyDE drafts $0.004; embeddings < $0.001; notebooks ~$0.01).
