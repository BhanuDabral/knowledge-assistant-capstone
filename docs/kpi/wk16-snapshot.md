# KPI Snapshot — Week 16 — the agent as a LangGraph graph (`graph_version = langgraph`)

> The RAG path (`/ask`) is unchanged in W16: dense retrieval, k = 3, prompt v2, gpt-4o-mini, semantic cache 0.95 +
> identifier guard, `kb_version = capstone_chunks_v2@2026-Q4`. KPIs 1–4 and 8 carry over from wk15. New in W16:
> `/agent` runs on a LangGraph StateGraph (`src/agents/graph.py`, ADR 0007). It uses the same router, tools,
> defenses and memory as the loop, and adds two guardrails: a PII check on the question and a $0.002 cost cap.
> It became the default only after it matched the loop on a rule written before the runs.

## The 8-KPI dashboard

| # | KPI | wk16 (graph) | Source | vs wk15 (loop) |
|---|---|---|---|---|
| 1 | Task success rate | **0.40** (8/20) | W5 judge, `/ask` path | carried over |
| 2 | Grounded response rate | **0.66–0.69** | RAGAS faithfulness, `/ask` path | carried over |
| 3 | Hallucination rate | **0.31–0.34** | 1 − faithfulness (a proxy) | carried over |
| 4 | Retrieval hit rate | **0.83** (15/18) | page hit@3 | carried over |
| 5 | Tool success rate | **1.00** (20/20) | `w16-graph-kpi5` | = (`w14-llm-1` 20/20) |
| 6 | Cost / query | `/agent` **$0.00042** (KPI-5 set) · memory set OFF **$0.00047** / ON **$0.00047** | `w16-graph-kpi5`, `w16-graph-mem` | = ($0.00042 · $0.00043–0.00048) |
| 7 | Latency p50 | `/agent` **3.09 s** (p95 12.0 s) | `w16-graph-kpi5` | slower than `w14-llm-1` (2.69 s / 6.5 s); the graph itself adds ~5 ms (below), so this is model/network variance. Watch in W17 |
| 8 | Escalation rate | N/A (W17, no HITL yet) | — | unchanged |

## Graph vs loop: the switch rule (ADR 0007 §5)

| # | Check | Graph | Loop baseline | Pass |
|---|---|---|---|---|
| 1 | Offline equivalence (gauntlet S1–S6 + memory hooks) | identical result on 6/6 + 4/4 | — | ✓ |
| 2 | PII false positives on the measured question sets | 0 / 131 | — | ✓ |
| 3 | KPI 5 | 20/20 | 20/20 | ✓ |
| 4 | Live failure survival | 5/5 | 5/5 | ✓ |
| 5 | Memory ON vs OFF (one run) | gain +2, no regression, conflict 2 = 2 | +2 / +3 | ✓ |
| 6 | Guardrails fired on these runs | cost_limit 0 · PII 0 | — | ✓ |

## The guardrails (new)

| Guardrail | Failing scenario (test) | What happens |
|---|---|---|
| `pii_check` | NRIC + email + SG mobile in the question (`test_pii_check_blocks_pii`); names (`test_names_are_redacted_but_a_capitalised_verb_is_not`) | `[NRIC] [EMAIL] [PHONE] [PERSON]` reach the model, never the raw text; the answer ends with a note; the API echoes and logs the redacted question. A name counts only if every word is a proper noun: 0/131 false positives ("Convert" kept) |
| `cost_limit` | every routing step costs $0.0015, the model never stops (`test_cost_limit_routes_to_degradation`) | after 2 thinks ($0.003 ≥ $0.002) no third model call; partial answer from the last good tool result, `stop_reason = cost_limit` |

The course's own PII regex let the NRIC and the SG phone number through, and redacted plain reference numbers
(`test_the_course_regex_would_have_let_the_nric_and_sg_phone_through`).

## Overhead of the graph (offline, n = 200, two tool steps, scripted router)

| Runtime | Median | p95 |
|---|---|---|
| loop | 0.02 ms | 0.02 ms |
| graph, regex PII | 1.74 ms | 2.46 ms |
| graph, regex + Presidio PII | 4.53 ms | 5.65 ms |

## Tests

`pytest tests`: **348 passed** (wk15: 323 → +25 in `tests/test_graph.py`: guardrails 7, course bugs G1–G6 7,
equivalence 7, the diagram 1, API/runtime 3). `pytest eval`: 27 passed, 1 skipped.
`scripts/m2_check.py`: passed. Live cost this week: about $0.022.
