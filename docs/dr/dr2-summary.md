# DR #2 — Singapore AI & Data Governance Assistant — Retrieval + KB lifecycle defense

> Evidence: `docs/kpi/wk12-snapshot.md` (KPIs + trajectory) · ADR 0001 §18 (v2, M2) · `docs/wk12-debug-trace.md`.
> **Revised after DR #2 peer feedback** (18/20; challenges and responses in ADR 0001 §19). Review decision: a credible
> M2 defense with conditions; a green regression gate is not release readiness.

## 1. Problem framing
Practitioners need quick, **sourced** answers from Singapore's AI and data-governance frameworks (IMDA, PDPC, MAS),
spread across 15 long public PDFs. Constraints: every answer grounded in the documents and citing them; decline when
the corpus doesn't cover it (g019 EU AI Act, g020); cheap per query; the documents get updated. RAG wins over a
model-only answer (W6: judge accuracy 1.65 → 2.55; plain gpt-4o-mini invented a fifth FEAT principle in W1). Fine-tuning
alone does not provide citable, refreshable evidence when documents change (an architectural assessment; fine-tuning
was not measured).

## 2. Retrieval choices (trade-offs, with KPI evidence)
- **Dense, text-embedding-3-small, Qdrant (HNSW ef 256), sentence-meta chunks ≤ 500 chars.** KPI #4 page hit@3 15/18
  (proxy: page-level match). Rejected: 3-large (same hit rate at 6.5× the price), local MiniLM (11–12/18),
  heading-split chunks (13/18).
- **No hybrid, no reranker, on this query set.** Measured in W9 (`scripts/measure_retrieval.py`, capstone_chunks_v2,
  20 golden questions): hybrid + rerank tied on hit@3 (15/18), MRR fell 0.778 → 0.680, and g001 went from right to
  wrong. These questions are long and natural-language, with few codes, so BM25 added noise here; that conclusion is
  limited to this set.
- **k = 3.** k = 5 tested in W12 against a rule written first (task success ≥ +10 pp, no metric below its bar, cost
  < +50 %). Two live runs each, same 20 questions (repeat runs show noise, not independent samples):

  | | k = 3 (wk11-live-1 / -2) | k = 5 (wk12-k5-1 / -2) |
  |---|---|---|
  | Task success (n = 20) | 8/20 · 8/20 | 9/20 · 10/20 (+7.5 pp pooled: 16/40 → 19/40; 20/40 needed) |
  | Faithfulness (n = 18 answerable) | 0.717 · 0.739 | 0.795 · 0.804 |
  | Context recall (n = 18) | 0.484 · 0.456 | 0.614 · 0.697 |
  | Latency p95 (n = 20, cold) | 3.5 s · 3.3 s | 4.9 s · 4.1 s |
  | Cost / query | $0.00017 | $0.00021 (+24 %) |

  Paired by question: k = 5 gained g006, g011 (both runs), g002, g020 (one run each); lost g001 (both runs) and g019
  (one run). The bar was missed by one success in 40 trials, so k stays 3. A small-sample decision, not a verdict on k.

## 3. KB lifecycle (failure handling)
- **Updates never delete:** old chunks get `deleted_at` (IsEmptyCondition filter; IsNull matched 0 of 5,230 live
  chunks), new chunks are inserted, every version is listed and restorable (`update_document.py --history/--restore`).
  Live test on FSM-N05: update, re-run, rollback, hit@3 15/18 throughout. **History retained**; full eval
  reproducibility needs a version manifest (corpus hash, chunker, prompt, model, index settings), planned for Phase 3.
- **Cache invalidation is part of every update**, by default; a stale-cache incident runbook was rehearsed end to end
  (W10). The identifier guard blocks look-alike false hits (3A vs 3C, FSM-N05 vs N06: 3/8 → 0/8 on 8 probes).
- **Gap found by the review, fixed after it:** updates ran tombstone → insert with no rollback, so a failed insert
  left the document with no live chunks and the cache uncleared (confirmed by fault-injection tests). Now: insert
  (all or nothing) → tombstone the previous live ids → clear the cache even on failure; the document always has a
  live version. **Tested offline only** (in-memory Qdrant), not yet on the Qdrant Cloud cluster. Still open, as
  Phase 3 gates: a cloud run on a throwaway collection, and revision-aware cache isolation under concurrent queries.

| Failure mode | Working defense today | Planned fix (not yet built) |
|---|---|---|
| Stale cached answer | clear-on-update; evals bypass the cache | revision-aware cache keys |
| Content split across chunks (g011) | traced to rank 4 | keep lists with lead-in / neighbour chunk |
| Look-alike chunks outrank the right one (g001) | k stays 3 | ranking fix, chunk-level labels |
| Out-of-corpus question (g019, g020) | **declines, but redirects need correction**: g019 and g020 point to unrelated documents | fix the redirect rule; adjudicate refusals by hand |
| Failed update | old version stays live (insert first; partial insert deleted); cache cleared | revision-aware cache isolation |
| Infra outage | 60 s timeouts, retries; W11 credit outage and suspended cluster diagnosed from symptoms | — |

## 4. The 8-KPI dashboard (with trend)
Task success **0.40** (n = 20, judge) · grounded **0.66–0.69** (faithfulness, n = 20) · hallucination **0.31–0.34**
(proxy: unsupported-claim density) · retrieval hit rate **0.83** (proxy: page hit@3, n = 18; KPI #4 reconciled from
W11's context-precision stand-in) · cost **$0.00017** cold · latency p50 **2.75–3.08 s**, p95 **3.3–3.5 s** (n = 20 per
run, cold) · tool success and escalation **N/A** (W13 / W17). Cache hits only: ≈ 425× cheaper ($0.0000004) and
≈ 11–13× faster (0.24 s). Trend: hit rate 14 → 15/18 at W7 and flat since; quality flat. Gate: `pytest eval/` with
baseline-anchored regression bars (not release targets). M1 targets (ADR §5): accuracy not met (2.45–2.55; target
revised ≥ 3.5 → ≥ 3.0 after DR #2 because the oracle scored 3.25), honest refusals 2/2 not met, p95 < 10 s and
≤ $0.01 met.

## 5. Open trade-offs & next steps
- **Retrieval is a demonstrated bottleneck**, by two causes: content split across chunks (g011: the list sits one chunk
  after its lead-in) and right chunks outranked by look-alikes (g001). A deeper k helps the first and hurts the second.
- **Measurement limits:** page-level KPI #4 over-counts split content (g011 counts as a hit); the task-success judge
  checks groundedness against the ideal answer, not the passages (g001 at k = 3 succeeds with faithfulness 0.0 / 0.29);
  the judge scored the same wrong g020 redirect 2/2, 2/2 and 4/3.
- **Staged Phase 3 plan (from the review):**
  1. Make results interpretable: chunk-level answer labels; adjudicate g001, g011, g019, g020; report correctness,
     passage support and safe refusal separately.
  2. Change one retrieval cause: lists with lead-ins or bounded neighbour expansion; rerun k = 3 and k = 5 paired, with
     fixed, recorded settings.
  3. Test generalisation: an unseen, varied holdout set, targets set before seeing results.
  4. Gate the rollout: interruption, rollback and cache-isolation checks; no stale or deleted evidence, no misleading
     refusal redirects.
