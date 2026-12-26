# KPI Snapshot — Week 17 — planning, reflection and the human-approval gate

> The RAG path (`/ask`) is unchanged in W17: dense retrieval, k = 3, prompt v2, gpt-4o-mini, semantic cache 0.95 +
> identifier guard, `kb_version = capstone_chunks_v2@2026-Q4`. KPIs 1–4 carry over from wk16. New in W17 (ADR 0008):
> - the graph gains `plan` (meta-decision + advisory plan), `reflect` (deterministic retry check) and `approval`
>   (`interrupt()` for side-effecting tools);
> - a 5th tool, `send_answer_email` (demo outbox, allowlisted teams);
> - every approval decision goes to `data/approval_log.db`;
> - `POST /agent/stream` sends typed events to the UI.
>
> The rules were written before the live runs: [wk17-rules.md](wk17-rules.md).

## The 8-KPI dashboard

| # | KPI | wk17 | Source | vs wk16 |
|---|---|---|---|---|
| 1 | Task success rate | **0.40** (8/20) | W5 judge, `/ask` path | carried over |
| 2 | Grounded response rate | **0.66–0.69** | RAGAS faithfulness, `/ask` path | carried over |
| 3 | Hallucination rate | **0.31–0.34** | 1 − faithfulness (a proxy) | carried over |
| 4 | Retrieval hit rate | **0.83** (15/18) | page hit@3 | carried over |
| 5 | Tool success rate | **1.00** (20/20), with 5 tools and the planner on `auto` | `w17-graph-kpi5` | = (20/20, 4 tools) |
| 6 | Cost / query | `/agent` **$0.00048** (KPI-5 set) · multi-step set $0.00067 (no plan) / $0.00082 (plan) | `w17-graph-kpi5`, `w17-plan` | +$0.00006 on the KPI-5 set (a longer tool list in every prompt) |
| 7 | Latency p50 | `/agent` **3.13 s** (p95 12.9 s) | `w17-graph-kpi5` | ≈ (3.09 s / 12.0 s) |
| 8 | Escalation rate | **0/20** on the KPI-5 set (target 0) · **2/2** email requests reached the gate in the live UI (target all) | `w17-graph-kpi5`, live UI | **new: was N/A** |

KPI 8, as defined for W17: the share of `/agent` runs that handed a decision to a person (an approval request),
reported per set. Out-of-scope escalation is not a feature yet, so it is not counted.

## The rules (written before the runs)

| # | Rule | Result | Pass |
|---|---|---|---|
| R1 | KPI 5 = 20/20, with 0 plans and 0 approval requests | 20/20 · 0/20 · 0/20 | ✓ |
| R2 | plan ≥ no plan on the 6 multi-step questions (hand-checked); no cost-cap stops | **4/6 = 4/6**, 0 stops | ✓ (tie, weak evidence) |
| R3 | live approve → 1 outbox row + 1 `approved` row; reject → 0 outbox rows + 1 `rejected` row | exactly that | ✓ |

## The W17 measures the lab asks for

| Measure | Value | Source |
|---|---|---|
| Mean plan length | **2.17** steps (6 planned runs) | `w17-plan` |
| Runs planned | KPI-5 set **0/20** (one-tool questions skip planning) · multi-step set 6/6 | `w17-graph-kpi5`, `w17-plan` |
| Plan vs no plan, multi-step set | tool calls 15 vs 13 · cost $0.00491 vs $0.00401 (+22 %) · mean latency 7.77 s vs 6.67 s | `w17-plan` |
| Reflection-triggered retries | **2** in 12 multi-step runs (1 per arm); both caught a real silent failure, neither turned it into a right answer | `w17-plan` |
| Approval requests | 2 in the live UI demo (1 approved, 1 rejected); 0 on every measured set | `approval_log.db`, screenshots |

The planning traces are in [`docs/wk17-planning-traces/`](../wk17-planning-traces/): 6 planned runs, with chunk ids
only and no passage text. The hand-check is in [`docs/eval/runs/w17-plan.md`](../eval/runs/w17-plan.md).

## What the runs showed
- **Planning helps ordering, not targeting.** On ms_3 the plan split the question into one count per year (7 + 4 =
  11). Without the plan, the model wrote one wrong query and answered 3 + 3 = 6. On ms_4, both arms answered
  with the year of the wrong document (Veritas 3A, 2022, not FEAT 2018), because retrieval surfaced Veritas.
- **Reflection catches silent failures and still cannot fix the target.** It fired on a `YEAR()` SQL error and on a
  0-row `LIKE`. The retries ran, and both found a wrong answer.
- **The step budget stopped a loop before the gate.** The first live email request (*"Summarise the four FEAT
  principles and email…"*) searched 4 times and stopped at `max_steps`. No approval was requested and nothing was
  sent. This is the known FEAT loop (doc_1 in KPI 5, in W16 too).
- **Unverifiable citations.** In 3 of 12 multi-step answers the model shortened chunk ids (`[7:31]`,
  `chunks: c602, c4`). The W14 guard matches full ids only, so these pass unflagged. Carried to W18.

## Tests
393 offline tests (W16: 348; W17 adds `tests/test_planning.py` 22 and `tests/test_hitl.py` 24 and drops one W16
case whose behaviour changed by design: the graph now pauses instead of blocking). Evidence:
`docs/kpi/wk17-screenshots/`.

## Not done / limits
- Paused approvals are lost on an API restart (MemorySaver): the API answers 404 and nothing is sent.
- `user_id` is typed, not authenticated (demo).
- No `token` events: the agent's answer is not streamed from the model.
