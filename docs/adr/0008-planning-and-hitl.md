# ADR-0008: Advisory planning, deterministic reflection, and a human-approval gate for side effects

- **Status:** Accepted (W17). The rules in `docs/kpi/wk17-rules.md` were fixed before the live runs, and all three
  passed (§6). R2 passed on a tie, which is weak evidence.
- **Date:** 2026-12-26
- **Author:** Bhanu Dabral
- **Related:** ADR 0007 (the graph these nodes join), ADR 0005 (DefensePolicy: permissioning now has an "approved"
  path), ADR 0004 (tools; the 5th tool follows the same contract), ADR 0002 (all `/agent` additions are optional
  fields; contract v1 kept); ADR 0001 §24; `docs/wk17-agent-graph.md`; `docs/kpi/wk17-snapshot.md`

## 1. Context

W17 teaches two things. The first is planning: a planner-executor writes a plan first, a reflection step checks
each result, and a cheap meta-decision chooses whether to plan at all ("plan when ≥ 3 tool calls are expected,
skip when ≤ 2"). The second is human-in-the-loop: five patterns (approval gate, confidence threshold, escalation,
reversible vs irreversible, audit trail), LangGraph's `interrupt()` + `Command(resume=…)` with a checkpointer, an
`approval_log` table, and typed streaming events over FastAPI. The lab asks for:
1. a planner, reflection and the meta-decision in our graph;
2. typed events streamed to the UI;
3. one approval gate on a risky tool, with working approve and reject paths;
4. the audit table;
5. a KPI snapshot in which KPI 8 (escalation) becomes measurable.

One fact shaped the design: **the capstone had no risky tool.** All four W13 tools are read-only, and the W14
DefensePolicy blocks any `has_side_effects` tool outright.

## 2. What the course code got wrong (probe, run before building)

Both notebooks run green offline as shipped (13 and 15 cells). Driven past the happy path, the course code showed
nine weaknesses (`docs/kpi/wk17-screenshots/course-probe.png`):

| # | Course behaviour | What the capstone does instead | Pinned by |
|---|---|---|---|
| P1 | `needs_planning` counts substrings, so "standards" and "handbook" count as "and": *"How many brand standards are there?"* gets a plan | whole-word signals grouped by tool kind; plan only when ≥ 2 distinct tool intents appear | `test_p1_words_that_merely_contain_and_do_not_trigger_a_plan` (runs the course function too) |
| P2 | the reflect node computes "redo" and then ignores it | `reflect` acts on it: one more think, with a note (max 1 per run) | `test_p2_a_redo_verdict_is_acted_on` |
| P3 | a planned unknown tool raises `KeyError` | `validate_plan` drops unknown tools and records why | `test_p3_p4_…` |
| P4 | a prose plan raises `JSONDecodeError` | an unusable plan means no plan, and the run carries on | `test_p3_p4_…`, `test_an_unusable_plan_means_no_plan_not_a_crash` |
| P5 | the executor runs a planned `send_email` with no gate | the plan is advisory; every call still goes through think → approval → policy | `test_p5_a_planned_side_effect_still_waits_for_a_person` |
| P6 | `resume == 'approve'` exactly: "Approve" is silently a rejection | case-insensitive approve; anything else fails closed and is logged verbatim; the API accepts only `approve` / `reject` (422) | `test_p6_…`, `test_api_reject_flow_and_input_checks` |
| P7 | the gate never writes the audit log (a separate helper does) | the approval node writes the row itself, after the decision | `test_approve_runs_the_tool_once_and_the_gate_writes_the_audit_row` |
| P8 | `approval_log` sits in the side-DB, where the agent's own `query_sql` can SELECT it | its own file, `data/approval_log.db`; `query_sql`'s authorizer also denies any table but `document_metadata` | `test_p8_the_agent_cannot_read_the_approval_log` |
| P9 | a pending approval lives only in `MemorySaver` and is lost on restart | **kept**, but documented: the API answers 404, never guesses, and nothing is sent | `test_p9_a_restart_loses_the_paused_run_and_says_so` |

The capstone tests were written alongside the code, not before it. The red evidence for the course versions is the
probe output; P1's test also runs a copy of the course function.

## 3. Decisions

### 3.1 The gated tool: `send_answer_email`, a demo outbox (user's choice of three options)
- `has_side_effects = True`, `idempotent = False`. It never sends anything: a call that runs writes one row to
  `data/outbox.db` (git-ignored).
- **Recipients are an allowlist** (`compliance-team`, `risk-team`, `data-protection-officer`), not free addresses.
  There are two reasons. The W16 PII guard redacts email addresses before any model call, so a typed address could
  not reach the model anyway. And a free `to` field would let a prompt injection in a retrieved passage send corpus
  text to any outside address.
- On the **loop runtime** it is always blocked: the loop has no approval step. The bare (unhardened) loop now blocks
  it too.

### 3.2 The gate: `interrupt()` in an `approval` node
- `think → approval` happens only for a tool whose contract says `has_side_effects`; the routing reads the
  contract, not a list of names.
- `interrupt({"type": "approval_request", tool, args, thread_id})` pauses the run.
  `resume(thread_id, decision, decided_by)` continues it with `Command(resume=…)`.
- **Approve** → the tool node calls `Agent._execute(…, approved=True)`. `DefensePolicy.guard(…, approved=True)` is
  the only way a side-effecting call runs, and it runs once (no retries).
- **Reject** → a `blocked` step: the tool never runs, and the model is told to say it was not sent. A second call
  to the same tool in the same run is rejected without asking again ("rejected earlier in this run"); that
  decision is logged too.
- **Concurrency:** the pending registry is popped under a lock, so two Approve clicks cannot send twice.
  Finished threads are deleted from the checkpointer at once.
- **Restart:** the checkpointer is in memory (`MemorySaver`), so a paused run does not survive an API restart (P9).
  `SqliteSaver` would fix that, but it needs a new package, and nothing was installed this week.

### 3.3 The audit trail: `src/agents/approvals.py`, `data/approval_log.db`
- Columns: id, ts (UTC), thread_id, requested_by, decided_by, tool_name, args (JSON, exactly what the approver saw),
  decision, raw_decision.
- One row for **every** decision: approved, rejected, auto-rejected, or not understood.
- `GET /approvals` shows the latest rows (demo only, no auth). `user_id` is typed, not authenticated.

### 3.4 Planning: deterministic meta-decision, advisory plan (user's choice)
- `needs_planning`: plan only when the question signals **≥ 2 distinct tool intents** (metadata, compute, web,
  content, email). This is lower than the course's "≥ 3 calls": with a 4-step budget, a 3-call question is already
  near the limit.
- Checked on the 20 KPI-5 questions (0 planned) and the 6 multi-step questions (6 planned).
- One model call (`LLMRouter.plan`, JSON mode) writes `{steps: [{tool, purpose}]}`. The plan is validated and given
  to `think` as fixed advisory text; it never executes anything itself.
- `PIPELINE_AGENT_PLANNER=auto|always|off` (default auto).

### 3.5 Reflection: deterministic, no extra model call (user's choice)
- After every tool call, `reflect` looks for **silent, fixable failures** (an empty SQL result, no passages, rejected
  arguments, an unknown tool). If it finds one, the next think gets one retry note (max 1 per run).
- It does not retry transient failures or an open circuit: W14 says to answer without the tool.
- It does not retry blocked calls: retrying a refusal would be evasion.
- Cost: $0. An LLM reflection would add one call per step.

### 3.6 Typed streaming: `POST /agent/stream` (NDJSON), additive
- `GraphAgent.stream_events()` turns each node's update into a typed event: `planning`, `tool_call`,
  `approval_request`, `approval_decision`, `tool_result`, `reflection`, `guard`, `final`.
- `run()` is the last event of the same stream, so the two cannot diverge (tested).
- **No `token` events:** the router's final answer is not streamed from the model (`/ask` streams real tokens), and
  chunking a finished answer into fake tokens would only be theatre.
- `/ask` and contract v1 are unchanged. The loop runtime streams only the final event.

## 4. Alternatives considered
- **Strict plan executor (course style):** rejected. It bypasses think's guards and runs planned side effects (P5).
- **LLM reflection per step:** rejected for now. Deterministic checks caught the two real retries in the live runs at
  no cost; an LLM check is the option if silent *semantic* errors show up (ms_4 below is one).
- **A shared side-DB for the audit log (course):** rejected (P8, and the W15 lesson that a reseed wipes shared tables).
- **SqliteSaver for durable approvals:** deferred. It needs a package install; the restart limit is documented and
  tested instead.

## 5. Rules (fixed before the live runs: `docs/kpi/wk17-rules.md`)
- **R1:** KPI 5 = 20/20, with 0 plans and 0 approval requests.
- **R2:** correct answers with the plan ≥ without it on the multi-step set, and no run reaches the cost cap.
- **R3:** live approve → 1 outbox row + 1 `approved` row; reject → 0 outbox rows + 1 `rejected` row.

## 6. Results
| Rule | Result | Pass |
|---|---|---|
| R1 | 20/20 strict · 0/20 planned · 0/20 approval requests · $0.0096 (`w17-graph-kpi5`) | ✓ |
| R2 | hand-checked: planner OFF **4/6**, ON **4/6**. ON fixed ms_3 (7 + 4 = 11; OFF said 3 + 3 = 6) and lost ms_5 (credited the Agentic AI framework to the GenAI framework). 0 cost-cap stops. Plan cost +$0.0009 total (+22 %), +1.1 s per question; mean plan length 2.17 (`w17-plan`) | ✓ (tie: weak evidence) |
| R3 | approve: 1 outbox row, 1 `approved` row; reject: 0 outbox rows, 1 `rejected` row, answer says it was not sent (`ui-live-*.png`, `hitl-live-r3-audit.png`) | ✓ |

**Reflection-triggered retries:** 2 in 12 multi-step runs. Both caught a real silent failure (a `YEAR()` SQL error;
a `LIKE` that matched 0 rows). Neither retry led to a right answer: the next query targeted the wrong thing.
Reflection gives the model a second chance; it cannot know the right target.

**KPI 8 (escalation rate, defined in the rules file):** 0/20 on the KPI-5 set; 2/2 email requests in the UI demo
reached the gate; 0/12 runs on the multi-step set. A first UI attempt (*"Summarise the four FEAT principles and email
the summary…"*) never reached the gate: it searched 4 times and stopped at the step budget. That is the same FEAT
loop as doc_1 in KPI 5, and nothing was sent.

Live spend: about **$0.021**.

## 7. Consequences
- `/agent` can now take one irreversible action, and only after a person approves that exact call. Every decision is
  auditable.
- Paused runs are lost on restart (404, nothing sent) until a durable checkpointer is installed.
- `user_id`/`decided_by` are not authenticated (demo). Real users need auth first; this was carried over since W15.
- Carried to W18:
  - the model shortens chunk ids (`[7:31]`, `chunks: c602`) in 3 of 12 answers, and the W14 guard misses them;
  - the FEAT-principles retrieval loop;
  - ms_4's wrong-document match;
  - a durable checkpointer;
  - out-of-scope escalation (the drill's "legal advice" case) as a real route.
