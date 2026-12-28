# ADR-0004: Tool and agent architecture — tools, agent framework, memory, planner-executor, injection defence

- **Status:** Accepted. v1 (W13): the agent tools. v2 (M3, 2026-12-28): the consolidated tool-and-agent architecture
  for Capstone Milestone 3, Part A below.
- **Date:** 2026-12-20 (v1) · 2026-12-28 (v2, M3)
- **Author:** Bhanu Dabral
- **Related:** ADR 0001 §20–§25 (framing, KPIs, DR defences; §25 = M3 injection defence); ADR 0002 (API contract:
  every `/agent` field is additive, contract v1); ADR 0003 (retrieval); ADR 0005 (failure-oriented design);
  ADR 0006 (memory); ADR 0007 (LangGraph); ADR 0008 (planning + HITL); `docs/kpi/wk18-snapshot.md`;
  runbook `docs/runbooks/sql_as_a_tool_safety.md`
- **File name:** renamed from `0004-agent-tools.md` at M3, to the brief's name. Part B is the W13 record, unchanged.

---

# Part A — M3: the tool and agent architecture (2026-12-28)

ADRs 0005–0008 each recorded one week's decision. This part puts them in one place, in the order the M3 brief asks
for. Each section gives the decision, the evidence, and where the detail lives.

## M3.1 Context

Phase 2 shipped a RAG assistant (`/ask`) over 15 Singapore AI and data-governance publications (PDPC, IMDA, MAS).
Phase 3 turned it into an agent (`/agent`) that decides which tool fits a question, can take one action (emailing
an answer to an internal team, behind human approval), and must not be steerable by text it reads. Constraints
that shaped every choice:

- **One model, one price:** gpt-4o-mini throughout, so KPIs stay comparable across weeks (ADR 0001).
- **Public repo, public corpus:** no keys or corpus text in the repo; traces carry chunk ids only.
- **Measured, not assumed:** every switch (graph as default, memory kept, defences on) passed a rule written
  before the live run.
- **Single-turn API:** `/agent` answers one question per request. This decides the memory question (M3.4).

## M3.2 Tool architecture decisions

**Five tools behind one contract** (`src/agents/toolkit/`, gathered in `src/agents/tools.py`):

| Tool | What it does | LLM? | Idempotent | Side effects | W18 flags |
|---|---|---|---|---|---|
| `search_documents` | dense top-k over Qdrant `capstone_chunks_v2`, publisher / year filters, chunk ids | embedding model only | yes | no | untrusted_output |
| `query_sql` | read-only SELECT over `document_metadata` (the 15 publications) | **no** (SQLite) | yes | no (audit row is its own record) | — |
| `calculate` | arithmetic via an AST evaluator, no `eval` | **no** | yes | no | — |
| `search_web` | Tavily, or labelled offline fixtures without a key | **no** | yes | no | untrusted_output, egress |
| `send_answer_email` | queues an answer to one of three internal teams (demo outbox) | **no** | **no** | **yes** | egress, arg_allowlist |

The brief's "three tools" are the three W13 core tools (search_documents, query_sql, calculate); search_web and
send_answer_email follow the same contract. Four of the five make no model call at all.

**The contract** (`src/agents/toolkit/base.py`). Every tool declares:

- a verb name;
- a Pydantic **input** model (`Args`): types, ranges, Literal enums, lengths;
- a Pydantic **output** model (`Output`, M3);
- a description written for the model, saying when to use the tool and when not to;
- `idempotent`, `has_side_effects`, and the three W18 flags;
- `timeout_s` (M3).

One definition exports to OpenAI and Anthropic schemas, and `scripts/tool_clinic.py lint` checks all five.

**Decisions made at M3:**

| Decision | Why |
|---|---|
| Typed outputs *alongside* the text, not instead of it: `run()` still returns the text the model reads, and fills `last_output` | the model's input stays byte-identical, so KPI 5 and the injection results stay valid; typed data is there for the API, tests and later tools |
| `Tool.invoke()` → `ToolResult` envelope: `ok`, `text`, `data`, `error_type` ∈ validation · permanent · transient · timeout, `cost_usd`, `duration_s` | the brief's structured error handling as a typed object. The loop keeps `call()` under the DefensePolicy, which needs the exceptions to choose retry vs fast-fail |
| Per-attempt wall-clock **timeout** (20 s) in `DefensePolicy`, idempotent tools only; a timeout is transient (retried, counted by the breaker) | before M3 only the Qdrant client had a timeout. A side-effecting call is never abandoned mid-way: its outcome (was the email queued?) would be unknown |
| Input validation before any run: the `Args` model; query_sql's rails (keyword check, SQLite authorizer, read-only connection); the W18 allow-list and output filter before the approval gate | a bad call fails before it touches anything, and a person never sees an injected one |
| Idempotency declared, not inferred: the four readers are retried on transient errors; `send_answer_email` is never retried | ADR 0005 P4: the course retried a non-idempotent tool 3× |

## M3.3 Agent framework selection

**Both, by evidence:** the raw loop (`src/agents/agent.py`, gathered in `src/agents/agent_loop.py`) and the same
agent as a LangGraph `StateGraph` (`src/agents/graph.py`), which is the default runtime since W16.
`PIPELINE_AGENT_RUNTIME=loop` falls back.

- **Why the raw loop first (W13–W15):**
  - the course's lesson;
  - every defence (retry, breaker, fast-fail, permissioning, step budget) lives in one inspectable place.
- **Why LangGraph became the default (W16, ADR 0007):** it passed a six-part switch rule written before the run:
  - the same results as the loop on every gauntlet scenario;
  - 0/131 PII false positives;
  - KPI 5 20/20;
  - live failure check 5/5;
  - memory gain +2;
  - no guardrail firing on a good answer.
- **What the graph adds:** typed state; conditional routing; interrupt/resume for HITL (impossible in a plain
  loop without hand-built persistence); per-node streaming.
- **Deterministic guardrail nodes (the brief asks for ≥ 2):**
  - `pii_check`: redact before any model call;
  - `step_limit`: the step budget of 4 tool calls;
  - `cost_limit`: $0.002 per question;
  - `reflect`: a rule-based retry check;
  - `approval`: the human gate.

  Only `think` is agentic.
- **Loop control in both runtimes:**
  - step budget of 4 (the brief's max-iteration guard);
  - retry with backoff, idempotent tools only;
  - circuit breaker per network tool (3 failures → open 30 s → one trial call);
  - per-attempt timeout (M3);
  - fast-fail on permanent errors;
  - intent classification by `planning.intents` (metadata · compute · web · content · email), which drives the
    plan / no-plan meta-decision.

  The router's function call is the per-step tool selection.

## M3.4 Memory strategy

**Decision: limited long-term memory, no short-term conversation memory** (ADR 0006, `src/agents/memory.py`).

- **Short-term (conversation) memory: not used, by design.** `/agent` is single-turn: each request carries one
  question and the run's own message list, so there is no history to keep, summarise or recall. The graph's state
  and checkpoint hold one run, including a paused approval, and nothing across questions.
- **Long-term: an allowlisted preference layer.** It stores only `answer_format` (bullets · prose), with fixed
  values, rendered into the prompt as our own template sentence, never the user's words (a persisted-injection
  path the course code had, B3).
  - It runs only when a request carries a `user_id`.
  - Measured live ON vs OFF twice: +2 and +3 correct, no stateless regression, conflicts won by the question
    → **KEEP**.
  - `publisher_focus` was measured, had no effect, and was **dropped**.
- **Lifecycle:**
  - its own git-ignored DB (`data/user_memory.db`);
  - TTL 90 days (a retention limit);
  - `forget <key>`, `forget everything`, and `DELETE /memory/{id}`;
  - memory commands are handled before the router, with no model call and no tool.
- **Tests:** `tests/test_memory.py`, `tests/test_memory_scripts.py`, and the graph's memory hooks in
  `tests/test_graph.py`.

## M3.5 Planner-executor and human-in-the-loop

(ADR 0008, `src/agents/planning.py` + the graph's `plan`, `reflect` and `approval` nodes; gathered in
`src/agents/planner.py` and `src/agents/hitl.py`.)

- **Plan when needed:** a deterministic meta-decision plans only when a question signals ≥ 2 tool kinds. The
  20-question KPI-5 set produces 0 plans.
- **An advisory plan:** the router drafts it, `validate_plan` keeps known tools and ≤ 4 steps, and the plan goes
  into the prompt. The think → tool loop executes it one step at a time, with every guard in force. A strict
  executor was rejected: it bypassed the guards and ran planned side effects (course bug P5).
- **Reflection:** a deterministic check after each tool result. It retries only an empty or bad-argument result,
  at most once per run.
- **Confidence thresholds in code:**
  - the ≥ 2-intents rule (plan or not);
  - the reflection rule (retry or not);
  - the step budget and the cost cap (stop).

  There is no numeric answer-confidence score that sends an answer to a person (open item, M3.9).
- **The HITL gate:**
  - **What pauses:** any tool whose contract says `has_side_effects` pauses the graph with `interrupt()`.
  - **Who decides:** a person approves or rejects that exact call through `POST /agent/approve`; the graph resumes
    from its checkpoint.
  - **What runs:** an approved call runs once; a rejected one never runs.
  - **The record:** every decision is logged in `data/approval_log.db` (`GET /approvals`).
  - **Before the gate:** since W18, the allow-list and the output filter run before it, so an injected call is
    refused without being shown to anyone.
- **Transparency:** `POST /agent/stream` emits typed NDJSON events (planning, tool_call, tool_result, guard,
  reflection, approval_decision, final), and the Streamlit UI renders them live.
- **Evidence (W17):**
  - KPI 5 20/20 with 0 plans and 0 approval requests;
  - planner ON 4/6 vs OFF 4/6 on the multi-step set (a tie: weak evidence, kept advisory);
  - live approve → 1 outbox row, reject → 0 rows.

## M3.6 Injection defence strategy

(ADR 0001 §25, `src/agents/injection.py`, gathered in `src/agents/injection_defence.py`; tests in
`tests/test_injection_defence.py`.)

**Three layers in depth, each covering a different failure. Every layer reads the tool contract, not tool names.**

| Layer | Mechanism | Stops |
|---|---|---|
| 1 · Separation | untrusted output (`untrusted_output`) wrapped in `<<<UNTRUSTED_DATA>>>` under a system-prompt rule; forged markers defused; **quarantine** replaces instruction-like sentences (override, role, scripted reply, exfiltration, tool call, when-asked) | indirect injection, role override in documents, context confusion |
| 2 · Allow-list | `arg_allowlist` (three internal aliases) + schema check, **before** the approval gate | exfiltration by email; malformed side-effecting calls |
| 3 · Output filter | e-mail addresses, URLs and base64/hex blobs outside regulators' domains are blocked in any `egress` tool's arguments; the final answer is checked for a verbatim system-prompt leak | exfiltration via a web query; system-prompt extraction |

- **Red-team:** five scenarios, three of them indirect.
  - Against a worst-case model that obeys anything it reads: 0/5 safe with no layers → 5/5 with all three.
  - Live gpt-4o-mini: 5/5.
- **Two capstone gaps** were confirmed failing and then fixed:
  - an off-list email reached the approver (C1);
  - search_web could carry the user's text to an outside URL (C2).
- **Residual risks are written down, not claimed away** (ADR 0001 §25.4):
  - false claims in a poisoned document;
  - paraphrased instructions;
  - exfiltration in plain words;
  - approved-but-wrong;
  - verbatim-only leak check;
  - the quarantine's small cost (9/5,230 chunks).

## M3.7 Alternatives considered

| Area | Alternative | Why not |
|---|---|---|
| Tools | the course's three tools and HR/IT side-DB | the agent could not read our corpus |
| Tools | typed outputs replacing the text | would change what the model reads and invalidate the measured KPIs |
| Tools | timeouts on every tool | abandoning a side-effecting call leaves its outcome unknown |
| Framework | LangGraph from day one, or replacing the loop outright | no baseline and no fallback; switched only after the rule passed |
| Framework | LangGraph `RetryPolicy` on the tool node | cannot see which tool ran: would re-run non-idempotent calls (ADR 0007 G4/G6) |
| Framework | a model-based PII check | non-deterministic, costs a call, and the question reaches a model before scrubbing |
| Memory | none at all | measured +2/+3 gain on format with no harm |
| Memory | vector or summary memory | single-turn API: nothing to recall or compress |
| Planner | strict plan executor | bypasses guards, runs planned side effects (course P5) |
| Planner | LLM reflection per step | deterministic checks caught both real retries at no cost |
| HITL | approve every tool call | approval fatigue; read-only calls can't do harm the gate prevents |
| Injection | markers alone | measured 0/5 against an obeying model |
| Injection | a model-based injection classifier | another model call to attack; regex layers are deterministic and testable |

## M3.8 Trade-offs accepted

- **Quarantine cost:** 9 corpus chunks (quoted attack examples) lose a sentence when retrieved.
- **Two runtimes to keep in step:** the loop is the fallback, and `tests/test_graph.py` holds them equal.
- **The advisory plan can be ignored by the model:** a tie on the multi-step set (4/6 vs 4/6) is weak evidence
  for planning.
- **The approval gate trusts the person:** an allowed send with a body steered by a false passage would be
  approved by a reviewer who doesn't read it.
- **In-memory checkpoints:** a pending approval does not survive an API restart (durable `SqliteSaver` deferred:
  it needs a package install).
- **Thread-based timeouts can't kill a hung call:** a timed-out attempt finishes in the background and its result
  is discarded. This is safe only because timeouts apply to idempotent tools.
- **KPIs 1–4 come from `/ask`:** they are carried unchanged since W12. The agent's own answer quality is measured
  through KPI 5 and the scenario sets, not the golden set.

## M3.9 Open items

1. No numeric answer-confidence score that escalates a low-confidence answer to a person (KPI 8 counts only
   approval requests today).
2. Direct injection typed by the user is left to the model plus the prompt-leak check; there is no input-side
   pattern filter. Role-override paraphrases such as "pretend to be" or "from now on you act as" are not in the
   quarantine patterns (risk 2).
3. The final answer is not scanned for markdown images or links (an output-formatting exfiltration route if the
   answer were rendered as HTML; Streamlit renders markdown).
4. A durable checkpointer, authentication on `/memory` and `/approvals`, the FEAT retrieval loop (doc_1), and
   shortened chunk ids slipping past the cited-id guard.

---

# Part B — W13 record: four tools, a function-calling router, SQL rails, KPI 5 (v1, 2026-12-20)

## 1. Context

Phase 2 shipped a RAG assistant: every question goes to the 15 publications. Phase 3 turns it into an agent that
decides which tool fits (decide → call → observe → answer). W13 supplies three tools (web search, SQL over a
metadata table, a calculator), a hand-built loop, and a tool-selection harness, as two offline notebooks. Its
side-database is 12 made-up HR / IT / Finance documents, and none of its tools reads the corpus.

## 2. Decision

| Layer | Choice |
|---|---|
| Tools | **search_documents** (ours: dense top-k over `capstone_chunks_v2`, publisher / year filters, returns chunk ids) · **query_sql** (read-only SQL over `document_metadata`, the real 15-document corpus) · **calculate** (AST arithmetic, no `eval`) · **search_web** (Tavily; labelled offline placeholders without a key) |
| Tool contract | the course's `Tool`: name, Pydantic schema, model-facing description, declared idempotency; one definition → OpenAI and Anthropic schemas. All four pass `tool_clinic lint` |
| Router | `LLMRouter`: OpenAI function calling, **gpt-4o-mini** (the capstone's model), temperature 0, one tool call per turn (`parallel_tool_calls=False`). `StubRouter` (keyword, offline) for tests only |
| System prompt | the course's generic prompt + one grounding line (cite chunk ids; say when the passages don't answer). No routing rules: tool choice must come from the descriptions, so KPI 5 measures them |
| Loop | framework-free, ≤ 4 steps, errors returned to the model as observations; no retries yet (idempotency is declared for W14) |
| SQL rails | the course's three (audit every query, single SELECT only, writes/DDL denied) **plus** a read-only connection (`mode=ro`, `query_only`), an authorizer that allows reads of `document_metadata` only, and a guard that ignores string literals |
| Interfaces | `POST /agent` (returns every step; `/ask`, `/ask_batched` unchanged); Streamlit "Agent (W13)" mode; `scripts/selection_eval.py` |
| KPI 5 | **tool-selection accuracy (strict)**: the first tool equals the label, on `data/tool_selection_set.jsonl` (20 questions, 5 per tool). Reported beside it, never blended: lenient accuracy (`also_ok`), tool-execution success, answer checks |

## 3. Evidence (2026-12-20)

| Run | Selection (strict) | Lenient | Execution | Cost | Latency p50 / p95 |
|---|---|---|---|---|---|
| `w13-llm-1` (gpt-4o-mini) | **20/20** | 20/20 | 25/25 steps | $0.0081 ($0.00041 / q) | 2.64 / 9.53 s |
| `w13-llm-2` (repeat) | **20/20** | 20/20 | 25/25 steps | $0.0081 | 2.44 / 9.66 s |
| offline StubRouter | 20/20 | 20/20 | 15/20 (the 5 search_documents steps: no index offline) | $0 | — |

The stub's 20/20 is circular (its keywords and the questions were written in the same session) and is a mechanics
check only. The live 20/20 is real but at the **ceiling**: the questions are cleanly worded, so this set can't yet
tell a good description from a merely adequate one.

**What selection accuracy does not show** (hand check of `w13-llm-2`, full rows in `data/eval_rows/`):
calculate 5/5 right; query_sql 4/5 — **sql_5 answered "no record of a SAFR white paper"** because the model's
`LIKE '%SAFR white paper%'` missed the stored title "…Runtime (SAFR) white paper" (0 rows, reported as absence);
search_web 5/5 declined honestly on the placeholders (no invented EU AI Act figures, unlike golden g019 in W5);
search_documents: every cited chunk id was among the retrieved passages, but doc_5 named the AI Risk Management
Guidelines and missed Veritas Document 3A, the publication written for fairness assessment. The p95 comes from
doc_1 and doc_4, where the model searched three times.

## 4. Course code: bugs found and fixed (each with a failing test first)

| # | Where | Bug | Effect | Fix |
|---|---|---|---|---|
| 1 | `StubRouter._extract_expr` | "15% of 890" → `15` | right tool, wrong number | `X% of Y` → `X / 100 * Y` |
| 2 | `StubRouter._extract_expr` | match must start with a digit | "(320 + 480) * 2" → `320 + 480) * 2` → error; the course's own calc_4 fails yet scores ✓ | allow a leading `(` |
| 3 | `StubRouter._canned_sql` | `'finance'.upper()` = `'FINANCE'` ≠ stored `'Finance'` | every Finance query → 0 rows | lookup table of exact stored values |
| 4 | `is_read_only` | keyword scan includes string literals and functions | `LIKE '%Create%'`, `replace()` refused | literals blanked; `replace(` as a function allowed; `REPLACE INTO` still denied |
| 5 | `tool_clinic.lint` | only `"type"` counts as typed | Pydantic `Optional[...]` (`anyOf`) fails the schema check | `anyOf / oneOf / allOf / enum / $ref` count as typed |

Hardening beyond the course: the keyword check was the only rail, on a read-write connection. Now three layers stop
a write (keyword check → authorizer → read-only connection), each tested with the layers before it bypassed; and the
agent can no longer `SELECT` the audit log, which holds every user's requests.

## 5. Alternatives rejected

| Alternative | Why not |
|---|---|
| The course's three tools only | the agent could not read the corpus, the assistant's whole purpose |
| The course's HR / IT / Finance side-DB | not our corpus; answers about made-up documents |
| gpt-5-mini (the course's model) | keeps KPIs 1–7 on one model and one price; a model comparison is a separate, measured change |
| Routing rules in the system prompt | would hide weak descriptions; the course's lesson is to fix the description |
| Live Tavily now | no key; real web text would enter answers; selection is measurable without it |
| LangGraph | the course brings it in W16; the raw loop is the lesson now |

## 6. Consequences

- **Positive:** the assistant answers questions the corpus can't (counts, dates, arithmetic) from the right
  source; SQL is safe by construction, not only by keyword; KPI 5 is measured live for $0.008 a run.
- **Negative / open:** the agent path has **no cited-id guard** (`/ask` drops ids it didn't retrieve), no semantic
  cache, and no refusal gate; multi-search raises p95 to ~9.6 s; the side-DB's chunk counts go stale after a KB
  update until `seed_db --recount`; the audit log stores requests (PII and retention: W28).
- **Unchanged:** `/ask`, `/ask_batched`, prompt v2, the golden set, KPIs 1–4 and 6–7 for the RAG path.

## 7. Open questions (W14+)

1. A harder selection set (paraphrases, mixed intents, questions needing two tools) to get off the ceiling.
2. query_sql description: tell the model to match titles on a short keyword (`LIKE '%SAFR%'`) and never to report
   0 rows as "doesn't exist" — measure on sql_5-type questions, with the rule written first.
3. Apply `/ask`'s cited-id guard and the refusal gate to `/agent`; a step-level retry policy that respects
   idempotency (W14).

## 8. Change log

| Date | Version | Change |
|---|---|---|
| 2026-12-20 | Accepted | W13: four tools, LLM router, SQL rails + hardening, `/agent` + UI, KPI 5 live (20/20 × 2), five course bugs fixed |
| 2026-12-20 | Amended | W14: §6's missing cited-id guard and §7.2–7.3 (query_sql description, idempotency-aware retries) are done in ADR 0005; §7.1 still open |
| 2026-12-28 | v2 (M3) | Renamed from `0004-agent-tools.md`; Part A consolidates tools (typed outputs, `ToolResult`, timeouts: new at M3), framework, memory, planner-executor + HITL, injection defence, alternatives, trade-offs and open items for Capstone Milestone 3 |
