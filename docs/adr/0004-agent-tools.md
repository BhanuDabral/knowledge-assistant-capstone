# ADR-0004: Agent tools — four tools, a function-calling router, SQL rails, KPI 5

- **Status:** Accepted (W13, Phase 3 opener)
- **Date:** 2026-12-20
- **Author:** Bhanu Dabral
- **Related:** ADR 0001 §5 (KPI 5), §20; ADR 0002 (API contract: `/agent` is additive); ADR 0003 §8 (retrieval);
  `docs/kpi/wk13-snapshot.md`; runbook `docs/runbooks/sql_as_a_tool_safety.md`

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
