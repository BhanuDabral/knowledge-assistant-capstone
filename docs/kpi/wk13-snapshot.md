# KPI Snapshot — Week 13 — Phase 3 opener (agent tools; KPI 5 goes live)

> The RAG path is unchanged in W13: dense retrieval, k = 3, prompt v2, gpt-4o-mini, semantic cache 0.95 + identifier
> guard, `kb_version = capstone_chunks_v2@2026-Q4`. KPIs 1–4 and 6–7 therefore carry over from wk12 (same
> configuration, not re-run). New: the agent (`POST /agent`, ADR 0004) and **KPI 5, measured for the first time**:
> two live runs, `w13-llm-1/-2` (`docs/eval/runs/`), on `data/tool_selection_set.jsonl` (n = 20).

## The 8-KPI dashboard

| # | KPI | wk13 | Source | vs wk12 |
|---|---|---|---|---|
| 1 | Task success rate | **0.40** (8/20) | W5 judge, `/ask` path | carried over (path unchanged) |
| 2 | Grounded response rate | **0.66–0.69** | RAGAS faithfulness, `/ask` path | carried over |
| 3 | Hallucination rate | **0.31–0.34** | 1 − faithfulness (a proxy) | carried over |
| 4 | Retrieval hit rate | **0.83** (15/18) | page hit@3 | carried over |
| 5 | **Tool success rate** | **1.00** (20/20, both runs) | tool-selection accuracy (strict): first tool = label, gpt-4o-mini, `scripts/selection_eval.py --llm` | **new** (was N/A) |
| 6 | Cost / query | **$0.00017** `/ask` cold · **$0.00041** `/agent` | candidate cost; agent = router tokens + tool costs | `/agent` new |
| 7 | Latency p50 / p95 | `/ask` 2.75–3.08 / 3.3–3.5 s · `/agent` **2.4–2.6 / 9.5–9.7 s** | wall time per question | `/agent` new |
| 8 | Escalation rate | N/A (W17, no HITL yet) | — | unchanged |

## KPI 5 in detail

| Measure | w13-llm-1 | w13-llm-2 |
|---|---|---|
| Selection accuracy, strict (**KPI 5**) | 20/20 | 20/20 |
| · search_documents / query_sql / calculate / search_web | 5/5 · 5/5 · 5/5 · 5/5 | 5/5 · 5/5 · 5/5 · 5/5 |
| Lenient (`also_ok` accepted; 3 questions carry one: doc_5, sql_5, web_5) | 20/20 | 20/20 |
| Tool-execution success (no error, denial or bad arguments) | 25/25 steps | 25/25 steps |
| Direct answers (no tool) · stopped at step budget | 0 · 0 | 0 · 0 |
| Cost · per question | $0.0081 · $0.00041 | $0.0081 · $0.00041 |
| Latency p50 / p95 | 2.64 / 9.53 s | 2.44 / 9.66 s |

Reading it honestly:
- **At the ceiling.** 20/20 twice means this set is too easy to rank descriptions; the course's aim (≥ 0.80) is met,
  but the next set needs paraphrases, mixed intents and two-tool questions (ADR 0004 §7).
- **The offline StubRouter also scores 20/20**, and that number means nothing: its keywords were written alongside
  the questions. Only the live router measures the tool descriptions.
- **Selection is not correctness.** Hand check of `w13-llm-2` answers: calculate 5/5 right · query_sql 4/5 (sql_5:
  `LIKE '%SAFR white paper%'` missed "…(SAFR) white paper", and the agent reported the document as missing) ·
  search_web 5/5 honest declines on the offline placeholders · search_documents: all cited chunk ids were retrieved;
  doc_5 named the AI Risk Management Guidelines, not Veritas 3A. The course's own selection harness scores its calc_4 ✓
  although the tool crashes: execution success is reported separately for that reason.
- **Latency:** the p95 is two questions (doc_1, doc_4) where the model searched three times; one-search questions take
  2–4 s. Within the M1 target (p95 < 10 s), but only just.

## W13 work

| | Result |
|---|---|
| Course notebooks (every code cell, top to bottom) | Notebook 1: 14 code cells, Notebook 2: 13, no errors (offline, $0) |
| Tool-design clinic | my diagnoses 5/6 graded correct; C5 answered in my own words (`docs/wk13-tool-clinic.md`); `lint good`: all four capstone tools pass all four principles |
| Course bugs | 5 found, each fixed with a failing test first (ADR 0004 §4); SQL rails hardened (3 layers) |
| Tests | `pytest`: 271 offline (+ `pytest eval`: 27) |
| UI + API | Streamlit "Agent (W13)" mode shows each tool step; "Ask (RAG)" unchanged; `/agent` declines a write request, 422 on an empty question |
| Evidence | `docs/kpi/wk13-screenshots/` — 01–12 terminal runs, 13–17 UI, 18 API checks |
| Week cost | ≈ $0.02 (two selection runs $0.016, UI + API checks ≈ $0.004) |

## Next

W14: the raw agent loop and failure-oriented design. Carry-overs: cited-id guard and refusal gate on `/agent`, a
harder selection set, the query_sql title-matching description fix (rule first), retries that respect idempotency.
