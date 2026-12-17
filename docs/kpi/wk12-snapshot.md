# KPI Snapshot — Week 12 — M2 · Phase 2 close (the 8-KPI dashboard)

> Drafted by Claude Code from the W6–W12 runs — review and reword before DR #2.
> Shipped configuration (unchanged in W12): dense retrieval, **k = 3**, prompt v2, gpt-4o-mini, semantic cache 0.95 +
> identifier guard, tombstones, `kb_version = capstone_chunks_v2@2026-Q4`. KPIs 1–3 and 6–7 come from the two live
> baseline runs of this configuration (`wk11-live-1/2`, `data/answers.db`); KPI #4 was re-measured on 18/12/2026
> (`scripts/measure_retrieval.py --modes dense`). Decisions: ADR 0001 §18 (v2, M2).

## The 8-KPI dashboard

| # | KPI | wk12 (shipped, k = 3) | Source | vs wk11 |
|---|---|---|---|---|
| 1 | Task success rate | **0.40** (8/20, both runs) | W5 judge (gpt-4o): accuracy ≥ 3 AND groundedness ≥ 3 | unchanged (same configuration) |
| 2 | Grounded response rate | **0.66–0.69** | RAGAS faithfulness (all 20) | unchanged |
| 3 | Hallucination rate | **0.31–0.34** | 1 − faithfulness: unsupported-claim density, a proxy | unchanged |
| 4 | Retrieval hit rate | **0.83** (15/18) | correct chunk in top-3: a top-3 chunk from an expected document overlaps an expected page | **reconciled — see below** |
| 5 | Tool success rate | N/A (W13 — no tools yet) | — | unchanged (N/A) |
| 6 | Cost / query | **$0.00017** (cold) · $0.0000004 on a cache hit | candidate cost: chat + query embedding | unchanged |
| 7 | Latency p50 / p95 | **2.75–3.08 s / 3.3–3.5 s** (cold) · 0.24 s on a cache hit | rag_answer wall time | unchanged |
| 8 | Escalation rate | N/A (W17 — no HITL yet) | — | unchanged (N/A) |

**Supporting metrics (18 answerable, two runs):** faithfulness 0.72 / 0.74 · answer relevance 0.81 / 0.84 · context
precision 0.44 · context recall 0.48 / 0.46 · judge accuracy 2.45 / 2.55 (of 4). Thresholds in `eval/thresholds.json`
(bar = lowest run − max(spread, 0.03)), enforced by `python -m pytest eval -q`.

## KPI #4 reconciliation (W11 → W12)

The programme defines KPI #4 as *the share of queries whose correct chunk is in the top-K*. The W11 dashboard reported
RAGAS **context precision (0.40)** in that row as a stand-in. From M2, KPI #4 is the canonical measure, which this
capstone has computed the same way since W6: **page hit@3 = 15/18 = 0.83** (a top-3 chunk from an expected document
whose page span overlaps an expected page). Context precision (0.44 answerable) stays as a **supporting** metric.
This is a change of **definition, not a quality change**: the system is the same; compare KPI #4 to hit@3 from now on.

**Known limit of the canonical measure (found in W12):** page-level matching over-counts when content is split across
chunks. g011 counts as a hit because chunk c177 touches page 30, while the answer list is in c178 at rank 4 and never
reaches the model (`docs/wk12-debug-trace.md`). A chunk-level label ("the chunk containing the answer") would read
lower; building those labels is a W13+ item.

## W6 → W12 trajectory

| KPI | wk6 | wk7 | wk8 | wk9 | wk10 | wk11 | **wk12** |
|---|---|---|---|---|---|---|---|
| Task success | 9/20 Y (+8 partial)ᵃ | — | — | — | — | 0.40ᵇ | **0.40** |
| Judge accuracy (1–4) | 2.55 | 2.55 | 2.50 | 2.50ᶜ | — | 2.45 / 2.55 | **2.45 / 2.55** |
| Grounded | 11/17ᵈ | 10/17ᵈ | 9/18ᵈ | 9/18ᵈ | — | 0.66 / 0.69ᵉ | **0.66 / 0.69** |
| Retrieval hit rate (page hit@3) | 14/18 | 15/18 | 15/18 | 15/18 | 15/18 | 15/18ᶠ | **15/18 (0.83)** |
| Cost / query (cold) | $0.00018 | $0.00017 | $0.000164 | $0.000164 | $0.000166 | $0.00017 | **$0.00017** |
| Cost / query (cache hit) | — | — | — | — | $0.0000004 | — | **$0.0000004** |
| Latency p50 (cold) | 2.81 s | 3.13 s | 3.28 s | 3.28 sᶜ | 2.53 s | 3.08 / 2.75 s | **3.08 / 2.75 s** |

ᵃ blind eyeball grading by me (13/20 counting partial as ½); not repeated until W11. ᵇ the W5 judge as KPI #1.
ᶜ dense, the default (hybrid + rerank measured but not adopted). ᵈ the W6 citation-support judge (answers fully
supported, of those answered). ᵉ RAGAS faithfulness: a different instrument; don't read wk9 → wk11 as a change.
ᶠ W11's dashboard showed context precision here; re-stated as hit@3 (reconciliation above). "—": not measured that week.

## KPI trajectory commentary

- **What improved:** retrieval moved once, at W7 (14 → 15/18, the sentence-aware chunker); cost and latency fell by
  orders of magnitude at W10, **for repeated questions only** (semantic cache: $0.0000004 and 0.24 s on a hit).
  Quality otherwise held steady while the system gained PII scrubbing (W8), tombstoned updates (W10) and an eval suite (W11).
- **What did not:** hybrid + rerank (W9) and HyDE gave no gain on this corpus; k = 5 (W12) improved every metric but
  missed the pre-set adoption bar and broke g001 (`docs/wk12-debug-trace.md`). Task success is 8/20: about half the
  answers are right and grounded.
- **What W12's debugging found:** retrieval is the binding constraint, through two different causes: lists split from
  their lead-in across chunks (g011, chunking) and right chunks outranked by look-alikes (g001, ranking). Those are the
  next fixes, measured against these numbers.
- **Still N/A:** tool success (#5, W13) and escalation (#8, W17); reporting a number there would be fabrication.
- **Cache health:** cache-hit vs miss task success 1/2 vs 7/18 in the W11 cache pass: two hits, no conclusion.

## W12 work

| | Result |
|---|---|
| Debugging drill (6 scenarios) | **6/6** classified from the traces (`docs/wk12-drill-diagnosis.md`) |
| Own system: g011 | retrieval (list split across chunks, answer chunk at rank 4) → k = 5 fixes it alone |
| k = 5 on the golden set (2 live runs) | task success 0.475 (+0.075, rule needed +0.10) · recall 0.66 (+0.19) · faithfulness 0.80 · cost +24 % · fixed g011, g006, broke g001 → **not adopted** |
| M2 readiness | `python scripts/m2_check.py --run-eval --api http://localhost:8000`: green |
| Week cost | ≈ $1.6 (two k = 5 runs ≈ $1.47, traces, API check) |

## M2 status

FastAPI service with the full W6–W11 pipeline (item 1) · `pytest eval/` green against baseline thresholds (item 2) ·
8 KPIs, 6 numeric + 2 honest N/A, with the trajectory (item 3) · ADR 0001 v2 (M2) consolidation (item 4) · DR #2
one-pager `docs/dr/dr2-summary.md` (item 5). Next snapshot: M3 (W18), after Phase 3 adds tools (KPI #5).
