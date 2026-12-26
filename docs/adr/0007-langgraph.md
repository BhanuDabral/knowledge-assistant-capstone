# ADR-0007: The /agent loop as a LangGraph StateGraph, switched on only by evidence

- **Status:** Accepted (W16). The switch rule in §5 was fixed before the live runs; all six checks passed (§6), so
  `/agent` runs on the graph by default and `PIPELINE_AGENT_RUNTIME=loop` falls back to the loop.
- **Date:** 2026-12-22
- **Author:** Bhanu Dabral
- **Related:** ADR 0004 (agent tools), ADR 0005 (failure-oriented design: the defenses moved into nodes here), ADR 0006
  (memory, now a node); ADR 0002 (`/agent` additions are optional fields, contract v1 kept); ADR 0001 §23;
  `docs/wk16-agent-graph.md` (the diagram); `docs/kpi/wk16-snapshot.md`

## 1. Context

W16 teaches agent workflows as graphs: a typed state, nodes that return partial updates, reducers for fields that
accumulate, conditional edges, and a recursion limit. The course's main point is the split between
**deterministic** steps (code that always does the same thing) and **agentic** steps (a model decides). It adds
guardrail nodes (PII check, cost limit), RetryPolicy, fallback edges, human-in-the-loop interrupts, Send fan-out,
persistence and streaming. The lab asks for three things: port the W13–W15 agent to LangGraph and keep the W14
behaviour, add `pii_check` and `cost_limit`, and show a KPI snapshot that matches W15.

Our agent has been a hand-written for-loop (`src/agents/agent.py`) since W13. It already has the parts the course
builds: a router, four tools, the W14 DefensePolicy, a step budget, a cited-id guard and W15 memory. What it does
not have is a PII guard on the question or a cost limit.

## 2. What the course graph got wrong (probe, run before the port)

Running W16 Notebook 2's graph code as shipped, in a local probe (the course notebook is not in this repo; the probe output is screenshot `docs/kpi/wk16-screenshots/02_course_graph_probe.png`):

| # | Finding | What the port does instead |
|---|---|---|
| G1 | The iteration guard (`iters >= 5`) ends the run with an **empty answer** and no stop reason | `step_limit` node writes the W14 stop message and `stop_reason = max_steps`; a `GraphRecursionError` backstop does the same |
| G2 | A tool name the model made up raises `KeyError` and **crashes the graph**; a missing required argument raises `ValidationError` | The `tool` node calls the loop's `_execute` under DefensePolicy: an unknown tool or bad arguments become a `degraded` step |
| G3 | The PII regex misses a Singapore NRIC (`S1234567D`), `+65 9123 4567` and `9123 4567`, and redacts `reference 202405123` and `paragraph 1234567890` | W8's `scrub_pii`: SG-aware regex leg + Presidio |
| G4 | `RetryPolicy` on a node re-runs the whole node: a send that timed out after sending ran **3×** | No RetryPolicy on nodes. Retries stay in DefensePolicy, which retries only `idempotent` tools and blocks side-effecting ones outright |
| G5 | Cost is a constant `$0.03` per think, and the gate runs only after a tool, so the answer-writing call is **never gated** | Real cost (router tokens + tool costs); the gate runs before **every** think |
| G6 | LangGraph's default `retry_on` does **not** retry `TimeoutError` and **does** retry a permanent error (a 401) | Same fix as G4: W14 `classify()` decides (timeouts retried, permanent errors not) |

## 3. Decision

**Build the graph alongside the loop (`src/agents/graph.py`, `GraphAgent`), reusing our parts as nodes. `/agent`
uses it only if it passes the rule in §5. `PIPELINE_AGENT_RUNTIME=loop|graph` chooses; the loop stays as the
fallback.**

### 3.1 Deterministic vs agentic

| Node | Kind | Why this kind |
|---|---|---|
| `pii_check` | deterministic | A safety rule must run every time and be testable; a model that "decides" whether to redact can decide not to |
| `memory` | deterministic | Allowlisted preferences rendered as our template text (ADR 0006 B3); `remember`/`forget` parsed, not interpreted |
| `think` | **agentic** | Which tool, with which arguments, or answer now: the open-ended choice a model is for (KPI 5 measures it) |
| `tool` | deterministic | Running a tool, retrying, blocking side effects and failing fast are policy, not judgement (ADR 0005) |
| gate (edges) | deterministic | Step budget and cost cap are limits; a limit the model can argue with is not a limit |
| `step_limit`, `cost_limit` | deterministic | Fixed messages; the cost-limit partial answer is the last good tool result, no model call |
| `finish` | deterministic | Cited-id guard (W14) + the PII note |

### 3.2 Where each W14 defense moved

| W14 defense (ADR 0005) | Loop | Graph |
|---|---|---|
| Permissioning (side-effect block) | `DefensePolicy.guard` | inside the `tool` node (same object) |
| Circuit breaker | `DefensePolicy.guard` | inside the `tool` node |
| Retry, idempotent tools only | `DefensePolicy.guard` | inside the `tool` node (not a node RetryPolicy: G4, G6) |
| Fast-fail on permanent errors | `DefensePolicy.guard` | inside the `tool` node |
| Step budget (`max_steps = 4`) | `for i in range(max_steps)` | gate edge → `step_limit` node |
| Cited-id guard | `result()` | `finish` node |
| *new* PII guard | — | `pii_check` node |
| *new* cost cap ($0.002) | — | gate edge → `cost_limit` node |

### 3.3 The two guardrails

- **pii_check: redact and continue.** Placeholders (`[EMAIL]`, `[PHONE]`, `[NRIC]`, `[CARD]`, `[IBAN_CODE]`) replace
  the text before any model call. The answer ends with a note naming the types, and the API echoes and logs the
  redacted question. The detector is W8's regex leg plus Presidio, names included, with one extra rule: a PERSON
  hit counts only if every word in it is a proper noun (spaCy part-of-speech). On 2026-12-22 PERSON redacted "Convert"
  in "Convert 90 minutes to hours." (the only hit in 131 set questions; spaCy tags it VERB). A first version dropped
  PERSON entirely; on the user's decision (2026-12-23) names are back in, with the proper-noun rule: 0/131 false
  positives, and "Asha", "John Tan", "Priya Raman" are redacted. Known limits: Presidio misses some names ("Ravi
  wants …"), and public figures named in a question ("Andrew Ng") are redacted too; organisations are never redacted.
  Without Presidio installed (it is in the optional `requirements-ingest.txt`), the
  regex leg runs alone (no name detection) and the result says `pii_detector: regex`.
- **cost_limit: $0.002 per question.** That is about 5× the mean /agent run ($0.00042 in W13–W15). When the spend
  so far reaches the cap before a think, the graph makes no further model call and returns the last good tool
  result as a partial answer, with `stop_reason = cost_limit`. A run can go past the cap by at most one think plus
  its tool call.

## 4. Alternatives

| Option | Why not |
|---|---|
| Replace the loop outright | A rewrite of the part every KPI depends on, with no fallback if the live numbers drop |
| The course graph as shipped | G1–G6 |
| `RetryPolicy` on the tool node | G4/G6: it cannot see which tool ran, so it would re-run non-idempotent calls and use the wrong error classes |
| A model-based PII check | Non-deterministic, costs a call, and the question would reach a model before it was scrubbed |

## 5. The switch rule (fixed before the live runs)

Offline (no cost, in `tests/test_graph.py`):

1. The graph returns the **same result** as the loop on all six W14 gauntlet scenarios and on the W15 memory hooks.
   Every field matches except latency.
2. No question in the measured sets is redacted (KPI 5, golden, paraphrases, memory, cold start, capstone questions: 131 questions).

Live, through the graph (`PIPELINE_AGENT_RUNTIME=graph`; about $0.02, approved):

3. **KPI 5** (`selection_eval --llm`, 20 q) **= 20/20**, matching W13/W14. One miss is allowed only if the same
   question also misses on the loop in a same-day re-run of that question alone, which would make it router
   variance rather than the port.
4. **Live failure check** (5 q) **= 5/5**, matching W14.
5. **Memory ON vs OFF** (12 q, one run) passes the W15 single-run rule: gain ≥ 2, no stateless regression,
   conflict ON ≥ OFF.
6. `cost_limit` fires on **none** of these runs, and `pii_redacted` is empty on all of them. Either one firing would
   mean the guard changed an answer it should not have.

All six pass → `/agent` switches to the graph (the default becomes `graph`). Any one fails → the loop stays the
default, the graph stays opt-in, and this ADR records which check failed. Every live pass is hand-checked, not just
the script's verdict (the W15 lesson).

## 6. Evidence

All runs on 2026-12-22, gpt-4o-mini + Qdrant `capstone_chunks_v2` (read only), `PIPELINE_AGENT_RUNTIME=graph`.
Live cost of the three runs: about $0.022 ($0.0085 + $0.0019 + $0.0112).

| # | Check | Result | Compared with | Pass |
|---|---|---|---|---|
| 1 | Offline equivalence | Same result dict (all fields but latency) on 6/6 gauntlet scenarios and on the memory hooks (3 users + a `remember` command) | the loop, same scripts | ✓ |
| 2 | PII false positives | 0 of 131 set questions redacted (Presidio on; re-checked 2026-12-23 with names in + the proper-noun rule: still 0, so the live runs below are unaffected) | — | ✓ |
| 3 | KPI 5 (`w16-graph-kpi5`) | **20/20**, 26/26 tool steps ok | `w14-llm-1` 20/20 | ✓ |
| 4 | Live failures (`w16-graph-live`) | **5/5**; L4's timeout retried 3× (the course default would not have: G6) | `w14-live-2` 5/5 | ✓ |
| 5 | Memory ON vs OFF (`w16-graph-mem`) | OFF 7/12 → ON 9/12; gain **+2**, no stateless regression, conflict 2/2 = 2/2 | `w15-mem-1/2` +2 (after the hand-check fix) / +3 | ✓ |
| 6 | Guardrails stayed out of the way | `cost_limit` fired 0 times (max cost per question $0.00136, 68% of the cap); `pii_redacted` empty on every row | — | ✓ |

Hand-checks (every pass was read, not just counted):

- KPI 5 `doc_1` and memory `P3` both ask for "the four FEAT principles" and stopped at the step budget after four
  searches. That is the same behaviour as the loop in `w14-llm-1` (`doc_1`) and W15 run 1 (the known-flaky FEAT
  question): router behaviour, not the port. Both are scored as the scripts' rules say (tool choice right for
  KPI 5; wrong for memory P3, in both arms).
- Live L2 tried each 401 once and left the breaker closed; L1 recovered on the third attempt; L5 made no tool call
  and the MAS rows are intact.
- Latency was higher in this run (KPI 5 p50 3.09 s / p95 12.0 s vs 2.69 s / 6.5 s in W14). Measured offline, the
  graph adds **~1.7 ms** per question (regex PII) or **~4.5 ms** with Presidio, against 0.02 ms for the loop (two
  tool steps, scripted router, n = 200). The live gap is model and network variance, not the graph. Latency was
  not in the switch rule, and the W17 snapshot should watch it.

Offline tests: `pytest tests` **348 passed** (323 → +25 in `tests/test_graph.py`). After the switch, the existing
W13–W15 API tests also run through the graph, because `build_agent` now returns a `GraphAgent` by default.

## 7. Consequences

- One more dependency (`langgraph>=1.0,<2`, in `requirements.txt`). It only runs when the graph runtime is on, but
  it is installed with the app.
- The graph has a picture (`docs/wk16-agent-graph.md`), generated from the code and pinned by a test, so the
  diagram cannot drift.
- Optional `/agent` response fields: `graph_version`, `pii_redacted`. `stop_reason` gains `cost_limit`. Contract v1
  is kept (ADR 0002).
- Not adopted this week: interrupts / human-in-the-loop (W17 is the natural place, next to the side-effect block),
  persistence via checkpointer (memory already has its own store), Send fan-out (the stretch, not run).
