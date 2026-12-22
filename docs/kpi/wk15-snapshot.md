# KPI Snapshot — Week 15 — memory (measured ON vs OFF before it was exposed)

> The RAG path (`/ask`) is unchanged in W15: dense retrieval, k = 3, prompt v2, gpt-4o-mini, semantic cache 0.95 +
> identifier guard, `kb_version = capstone_chunks_v2@2026-Q4`. KPIs 1–4 and 7–8 carry over from wk14. `/agent`
> without a `user_id` is the W14 agent. New in W15: an optional preference memory (ADR 0006), measured with
> **memory ON vs OFF** on twelve questions, two live runs.

## The 8-KPI dashboard

| # | KPI | wk15 | Source | vs wk14 |
|---|---|---|---|---|
| 1 | Task success rate | **0.40** (8/20) | W5 judge, `/ask` path | carried over |
| 2 | Grounded response rate | **0.66–0.69** | RAGAS faithfulness, `/ask` path | carried over |
| 3 | Hallucination rate | **0.31–0.34** | 1 − faithfulness (a proxy) | carried over |
| 4 | Retrieval hit rate | **0.83** (15/18) | page hit@3 | carried over |
| 5 | Tool success rate | **1.00** (20/20) | `w14-llm-1`; spot-check in W15: S1–S4 (4 KPI-5 questions) right tool + value, 4/4 OFF and ON, both runs | = |
| 6 | Cost / query | `/agent` OFF **$0.00043–0.00044** · ON **$0.00043–0.00048** | `w15-mem-1/2`, 12 questions each | ≈ (memory within run noise) |
| 7 | Latency p50 | `/agent` OFF **4.01–4.05 s** · ON **4.22–4.30 s** | wall time, `w15-mem-1/2` | not comparable to wk14 (different question mix) |
| 8 | Escalation rate | N/A (W17, no HITL yet) | — | unchanged |

## Memory: ON vs OFF (new)

Rule written before the runs (ADR 0006 §4). Correct = the stored preference was honoured (P, F), the answer is
unchanged (S), or the question beat the stored preference (C).

| Run | Preference P1–P4, F1–F2 (OFF → ON) | Stateless S1–S4 | Conflict C1–C2 | Gain | Prompt tokens ON vs OFF |
|---|---|---|---|---|---|
| `w15-mem-1` | 1/6 → **3/6** (4/6 before the hand-check fix) | 4/4 → 4/4 | 2/2 → 2/2 | **+2** | +15% (one 4-search stop) |
| `w15-mem-2` | 1/6 → **4/6** | 4/4 → 4/4 | 2/2 → 2/2 | **+3** | −1% |

**Verdict: KEEP (limited scope)**, so `/agent` `user_id` and the UI panel were built. Live cost of the
measurement: about $0.022.

| Preference | OFF honoured | ON honoured | Reading |
|---|---|---|---|
| `answer_format` (P1–P4) | 1/4 | 3/4 · 4/4 | works; the one ON miss was a step-budget stop on the known-flaky FEAT question |
| `publisher_focus` = MAS (F1–F2) | 0/2 | 0/2 · 0/2 | **no effect**: the model never filters to MAS → **dropped** from the allowlist (ADR 0006 §8.1) |

## The course drill (offline, mock router)

| Layer | Correctness ON vs OFF | Prompt cost (proxy) | Course verdict |
|---|---|---|---|
| Course semantics (any `remember`, stored in the system prompt) | 0.78 vs 0.78 | +24% | LIMITED / DROP |
| Same seeds through the capstone allowlist | 1.00 vs 0.78 | +31% (our template sentences are longer than raw facts) | KEEP |

Both rows are circular: the mock decides correctness from each question's label (bug B4). They show why scoping
matters but are not evidence. The live runs above are. The per-question classification is the user's drill:
`docs/wk15-memory-drill.md`.

## Tests

`pytest tests`: **323 passed** (W14: 295 → +14 memory layer, +11 drill/measurement rules, +3 API memory).
B1–B3 tests failed on the course `memory.py` first (3 failed), then passed on ours.
