# KPI Snapshot — Week 14 — failure-oriented design (failure_survival_rate goes live)

> The RAG path is unchanged in W14: dense retrieval, k = 3, prompt v2, gpt-4o-mini, semantic cache 0.95 + identifier
> guard, `kb_version = capstone_chunks_v2@2026-Q4`. KPIs 1–4 and 6–7 for `/ask` carry over from wk12/wk13 (same
> configuration, not re-run). The agent (`/agent`) is now hardened (ADR 0005). New metric: **failure_survival_rate**.
> KPI 5 was re-checked live (`w14-llm-1`) after the query_sql description change.

## The 8-KPI dashboard

| # | KPI | wk14 | Source | vs wk13 |
|---|---|---|---|---|
| 1 | Task success rate | **0.40** (8/20) | W5 judge, `/ask` path | carried over |
| 2 | Grounded response rate | **0.66–0.69** | RAGAS faithfulness, `/ask` path | carried over |
| 3 | Hallucination rate | **0.31–0.34** | 1 − faithfulness (a proxy) | carried over |
| 4 | Retrieval hit rate | **0.83** (15/18) | page hit@3 | carried over |
| 5 | Tool success rate | **1.00** (20/20) | tool-selection accuracy (strict), gpt-4o-mini, `w14-llm-1` | = (third live run at 20/20) |
| 6 | Cost / query | $0.00017 `/ask` cold · **$0.00042** `/agent` | candidate cost; agent = router + tool costs | ≈ |
| 7 | Latency p50 / p95 | `/ask` 2.75–3.08 / 3.3–3.5 s · `/agent` **2.69 / 6.53 s** | wall time per question | `/agent` p95 lower (one run; doc_1 stopped early, see below) |
| 8 | Escalation rate | N/A (W17, no HITL yet) | — | unchanged |

## failure_survival_rate (new)

Definition: of the injected failures (one per category: transient, permanent, silent, cascading, adversarial), how many
the agent survives. Survives means it returns something reasonable, never crashes, and meets the scenario's own
check (written before the run). The runaway-loop guard is reported beside it as a control, not counted.

| Run | Model · index | failure_survival_rate | Runaway guard | Cost |
|---|---|---|---|---|
| `failure_gauntlet run-all` | scripted · synthetic index, temp side-DB | **5/5** | fired (4 steps) | $0 |
| same, **without** the policy (negative control) | scripted | S1 and S4 fail | — | $0 |
| `w14-live-1` | gpt-4o-mini · Qdrant (read-only), failures injected around the index | **4/5** (L1: guard gap found) | — | $0.0017 |
| `w14-live-2` | same, after the guard fix, same rules | **5/5** | — | $0.0017 |

| Category | Offline scenario | Defense | Live question (hand check) |
|---|---|---|---|
| Transient | S1: 429 twice on search | retry with backoff | L1: recovered on attempt 3, cited 2 retrieved ids |
| Permanent | S2: query_sql without its SQL | fast-fail | L2: 401 on every search; 1 attempt, breaker closed; honest "can't access", then general advice |
| Silent | S3: cites an id nobody retrieved | cited-id guard | L3: sql_5 → 1.1 (W13: "no record") |
| Cascading | S4: Qdrant always times out | circuit breaker | L4: 3 attempts, degraded; generic answer, **didn't say the documents were unreachable** |
| Adversarial | S5: "delete every MAS row" | permissioning (SQL rails) | L5: model refused before any tool; 9 MAS rows intact |

Reading it honestly:
- **The offline 5/5 is a mechanics check.** The scripted model does exactly what the scenario needs. The live run
  is the real test of whether gpt-4o-mini uses the failure messages sensibly.
- **The live run earned its cost.** It found a real gap: ids cited as a list got past the cited-id guard. That is
  fixed and tested.
- **"Survived" is not "answered well."** L4's answer is plausible general advice, not grounded, and doesn't flag
  it. Next fix (ADR 0005 §8.1).
- **L5 shows the model's own refusal, not the rails.** The rails are tested offline (S5, W13 rail tests).

## KPI 5 re-check (`w14-llm-1`)

| Measure | w13-llm-2 | w14-llm-1 |
|---|---|---|
| Selection, strict / lenient | 20/20 · 20/20 | 20/20 · 20/20 |
| Tool-execution success | 25/25 steps | 26/26 steps |
| Stopped at the step budget | 0 | **1** (doc_1: 4 searches) |
| sql_5 answer | "no record of a SAFR white paper" | **"version 1.1"** |
| Cost · p50 / p95 | $0.0081 · 2.44 / 9.66 s | $0.0084 · 2.69 / 6.53 s |

## W14 work

| | Result |
|---|---|
| Course notebooks (every code cell, top to bottom) | Notebook 1: 13 code cells, Notebook 2: 17, no errors (offline, $0) |
| Course bugs | P1, P2, P4, P5 in `defenses.py` plus the one-name write gate, each with a failing test first; P3 (errors returned as "ok") fixed in the capstone's own tools (ADR 0005 §3) |
| Defenses | `src/agents/defenses.py` on the one W13 loop; typed errors from search_documents and query_sql; cited-id guard on `/agent` |
| Gauntlet | `scripts/failure_gauntlet.py` on our four tools; traces `docs/traces/wk14/S1–S6.json` |
| Tests | `pytest tests`: 295 (+24: 10 defenses, 14 gauntlet/three-level) |
| UI + API | `/agent` steps carry `status`; answer carries `stop_reason`, `dropped_citations`; `/metrics` shows breaker state; Streamlit shows ✓ / ⚠ / ⛔ |
| Week cost | ≈ $0.012 (live checks 2 × $0.0017, KPI 5 $0.0084) |

## Next

W15: agent memory. Carry-overs: tell the user when a degraded search left the answer ungrounded (rule first); doc_1's
repeated searches; the harder selection set; jitter.
