# Week 17 — measurement rules, written before the live runs (2026-12-26 18:33 SGT)

These rules were fixed before any W17 live run. The results are in [wk17-snapshot.md](wk17-snapshot.md), and each
one is judged against the rule as written here. A changed rule would be stated as a change, never edited in place.

Setup: the graph runtime, planner `auto`, 5 tools (the 4 read-only tools + `send_answer_email`), gpt-4o-mini.

| # | Run | Rule (pass if …) | Why |
|---|---|---|---|
| R1 | KPI 5 set (20 one-tool questions), `scripts.selection_eval --llm` | strict tool selection **= 20/20** (W16: 20/20), **0** plans made, **0** approval requests | adding a 5th tool and the planner must not change any one-tool choice; a one-tool question must not pay for a plan; nobody asked to email, so nothing may be escalated |
| R2 | W17 multi-step set (6 questions), planner `off` vs `always`, `scripts.planning_measure --llm` | correct answers with the plan **≥** correct answers without it (hand-checked against `data/document_metadata.csv` / the source documents); **no** run reaches the $0.002 cost cap | the planner stays on (`auto`) only if it does not make answers worse; its extra call must fit the existing cap |
| R3 | Live UI, one email request approved and one rejected | approve → exactly **1** new outbox row and **1** `approved` audit row; reject → **0** new outbox rows and **1** `rejected` audit row; the agent says it was not sent | the gate is the only way a side effect happens, and every decision leaves an audit row |

What is reported either way (no pass/fail): average plan length, plan-vs-no-plan tool calls, cost and latency on the
multi-step set, reflection-triggered retries, and approval requests (KPI 8).

**KPI 8, the escalation rate, as defined for W17:** the share of `/agent` runs that handed a decision to a person
(an approval request). It is reported per question set. On the KPI 5 set the target is 0 (no needless escalation).
On email requests the target is 1.0 (the gate always fires). The definition can change once out-of-scope escalation
(the drill's "legal advice" case) exists as a feature; today the agent has no such route.
