# DR #3 One-Pager: Singapore AI & Data Governance Assistant

**Bhanu Dabral** · Capstone Milestone 3 · Phase 3 (W13–W18)

## What I built in Phase 3

The Phase 2 RAG assistant became an agent (`/agent`) that picks a tool for each question and can take one action:
emailing an answer to an internal team. It runs as a LangGraph graph. Deterministic nodes do PII redaction, the
step budget, the cost cap, reflection and human approval; only `think` is agentic. The raw loop remains as the
fallback. Memory stores only the user's answer format. Planning is advisory and triggers only when a question
needs two kinds of tool.

## Three core tools

- **search_documents:** dense search over the 15 publications, filtered by publisher and year, returning cited
  chunk ids. This is the assistant's purpose.
- **query_sql:** read-only SQL over document metadata, because counts and dates live in a table, not prose.
  A read-only connection and a SQLite authorizer enforce it.
- **calculate:** arithmetic in an AST evaluator, with no `eval`. Models make arithmetic mistakes.

Each tool has Pydantic input and output models, a description saying when *not* to use it, and declared
idempotency. Two more tools follow the same contract: search_web, and send_answer_email behind the approval gate.

## Injection defence

There are three deterministic layers:
1. **Separation:** documents and web results are marked as untrusted data, and instruction-like sentences in
   them are quarantined.
2. **Allow-list:** only three internal recipients are allowed, and the check runs before a person is asked to
   approve.
3. **Output filter:** outside URLs, addresses and encoded data are blocked in outgoing arguments, and an answer
   that leaks the system prompt is replaced.

Against a model that obeys everything, five scenarios went from 0/5 safe to 5/5. Live gpt-4o-mini was 5/5.

## KPI movement, M2 → M3

| KPI | M2 (W12) | M3 |
|---|---|---|
| Task success · grounded · hallucination · hit@3 | 0.40 · 0.66–0.69 · 0.31–0.34 · 0.83 | unchanged (`/ask` untouched) |
| Tool success | N/A | 1.00 (20/20), every run since W13 |
| Cost / query | $0.00017 | `/agent` $0.00044 |
| Latency p50 / p95 | 2.75–3.08 / 3.3–3.5 s | `/agent` 2.90 / 6.05 s |
| Escalation | N/A | 0/20 benign; every email gated |

## Failure modes defended

| Failure mode | Defence |
|---|---|
| Transient or slow tools | retries and timeouts, idempotent tools only |
| Permanent errors; a failing service | fast-fail; circuit breaker |
| Invented citations | cited-id guard |
| Runaway loops | step and cost caps |
| Unapproved side effects | approval gate |
| Injection, exfiltration | the three layers |

Every defence is covered by offline tests (465 in total).

## Lessons and next steps

- **Lesson: don't rely on the model's own resistance.** A real model ignored every planted instruction, but a
  worst-case model showed that markers alone stop nothing (0/5).
- **Lesson: approval gates can show attacks to people.** An injected email reached the approver until the
  allow-list moved before the gate.
- **Next:** DR #2's staged retrieval plan (task success is still 0.40); a harder tool-selection set (20/20 is a
  ceiling); a confidence-based escalation route. False claims in a poisoned document still pass every layer.
