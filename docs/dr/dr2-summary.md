# DR #2 — Singapore AI & Data Governance Assistant — Retrieval + KB lifecycle defense

> Drafted by Claude Code from the W6–W12 evidence — review and reword in your own voice before DR #2.
> Evidence: `docs/kpi/wk12-snapshot.md` (KPIs + trajectory) · ADR 0001 §18 (v2, M2) · `docs/wk12-debug-trace.md`.

## 1. Problem framing
Practitioners need quick, **sourced** answers from Singapore's AI and data-governance frameworks (IMDA, PDPC, MAS),
spread across 15 long public PDFs. Constraints: every answer grounded in the documents and citing them; decline when
the corpus doesn't cover it (g019 EU AI Act, g020); cheap per query; the documents get updated. RAG wins over a
model-only answer (W6: judge accuracy 1.65 → 2.55; plain gpt-4o-mini invented a fifth FEAT principle in W1) and over
fine-tuning (citations needed; documents change; tombstoned updates keep history).

## 2. Retrieval choices (trade-offs, with KPI evidence)
- **Dense, text-embedding-3-small, Qdrant (HNSW ef 256), sentence-meta chunks ≤ 500 chars.** KPI #4 page hit@3 15/18.
  Rejected: 3-large (same hit rate at 6.5× the price), local MiniLM (11–12/18), heading-split chunks (13/18).
- **No hybrid, no reranker.** Measured in W9: hybrid + rerank tied on hit@3 (15/18) but MRR fell 0.778 → 0.680 and it
  turned g001 from right to wrong; this corpus has long natural-language questions, not codes, so BM25 adds noise.
- **k = 3.** Tested k = 5 in W12 (two live runs): recall 0.47 → 0.66, faithfulness 0.73 → 0.80, task success
  0.40 → 0.475, cost +24 %; it fixed g011 and g006 and broke g001. My pre-set bar was +0.10 task success; it missed,
  so k stays 3, and the two causes behind the flips are the next fixes (section 5).

## 3. KB lifecycle (failure handling)
- **Updates never delete:** old chunks get `deleted_at` (IsEmptyCondition filter; IsNull matched 0 of 5,230 live
  chunks), new chunks are inserted, every version is listed and restorable (`update_document.py --history/--restore`).
  Live test on FSM-N05: update, re-run, rollback, hit@3 15/18 throughout.
- **Cache invalidation is part of every update**, by default; a stale-cache incident runbook was rehearsed end to end
  (W10). The cache's guard blocks look-alike false hits (3A vs 3C, FSM-N05 vs N06: 3/8 → 0/8).
- **Failure modes handled:** stale cache (clear-on-update, evals bypass it), split content (traced, g011), retrieval
  of look-alike chunks (g001), out-of-corpus questions (declined: g019/g020), infra (60 s timeouts, retries; a credit
  outage and a suspended cluster were both diagnosed from symptoms in W11).

## 4. The 8-KPI dashboard (with trend)
Task success **0.40** (judge) · grounded **0.66–0.69** (faithfulness) · hallucination **0.31–0.34** (unsupported-claim
density) · retrieval hit rate **0.83** (page hit@3, KPI #4 reconciled from W11's context-precision stand-in) · cost
**$0.00017** cold / $0.0000004 cached · latency p50 **2.75–3.08 s** cold / 0.24 s cached · tool success and escalation
**N/A** (W13 / W17). Trend: hit rate 14 → 15/18 at W7 and flat since; cost and latency down by orders of magnitude for
repeated questions at W10; quality flat. Gate: `pytest eval/` with baseline-anchored bars.

## 5. Open trade-offs & questions
- **Open trade-off:** retrieval is the binding constraint, by two causes: content split across chunks (g011: the list
  sits one chunk after its lead-in) and right chunks outranked by look-alikes (g001). A deeper k helps the first and
  hurts the second. Next: keep lists with their lead-in (or retrieve the neighbour chunk), then re-test k.
- **Measurement limits I'd like challenged:** page-level KPI #4 over-counts split content (g011 counts as a hit);
  the task-success judge checks groundedness against the ideal answer, not the passages (g001 at k = 3); 20 golden
  questions decided k = 5 by a margin of 0.025.
- **Question for reviewers:** grow the golden set (and add chunk-level labels) before Phase 3 adds tools, or fix the
  retrieval causes first and re-measure on the current 20?
