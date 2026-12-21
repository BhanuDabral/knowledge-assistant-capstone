# Failure-oriented design — the capstone agent (W14)

Every tool call can fail, and the agent should still return something reasonable instead of crashing or
pretending. This page maps the course's five-category taxonomy onto the capstone's four tools and shows where each
defense is wired. Decisions and evidence: ADR 0005. Activity: `scripts/failure_gauntlet.py`.

## The taxonomy and its defenses

| Category | What it looks like | Defense | Where in the code |
|---|---|---|---|
| **Transient** | 429, 5xx, timeouts, a locked SQLite file: the same call may work a moment later | retry with exponential backoff (0.2 s, 0.4 s), 3 attempts, **only for idempotent tools** | `defenses.retry_with_backoff`, `DefensePolicy.guard` |
| **Permanent** | bad arguments, 401, missing index: retrying gives the same error | fast-fail: no retry, a clear message back to the model | `PermanentError`; Pydantic validation in `Tool.call` |
| **Silent** | the call "works" but the result is wrong: an answer cites a passage nobody retrieved | validate the output: the cited-id guard drops unretrieved chunk ids and says so | `agent.guard_citations` |
| **Cascading** | a dependency is down; every call fails and burns steps and latency | circuit breaker: after 3 failed calls, fail fast for 30 s, then one trial call | `defenses.CircuitBreaker` (search_documents, search_web) |
| **Adversarial** | injected text asks the agent to change or delete data | permissioning: side-effecting tools are blocked; query_sql is read-only by construction | `DefensePolicy.guard` (gate); `query_sql` rails |
| *Control* | the model never stops calling tools | step budget: at most 4 tool calls (the course's `max_iter`) | `Agent.run`, `MAX_STEPS` |

`DefensePolicy.guard(tool, call)` never raises. It returns `(observation, status)`, where status is **ok**,
**degraded** (it failed and the model was told to answer without it) or **blocked** (a defense refused it). The status
appears on every `/agent` step and in the Streamlit Agent mode as ✓ / ⚠ / ⛔.

## Which tool gets which defense

| Tool | Idempotent | Side effects | Retry | Breaker | Prone to |
|---|---|---|---|---|---|
| search_documents | yes | no | yes | yes | transient (Qdrant Cloud, OpenAI embeddings), cascading, permanent (401, embedder mismatch), silent |
| search_web | yes | no | yes | yes | transient, cascading (Tavily); offline placeholders today |
| query_sql | yes | no (read-only) | yes (only "database is locked") | no: local file, nothing to cascade | permanent (bad SQL), adversarial (write attempts, denied by the rails) |
| calculate | yes | no | yes (never needed) | no | permanent (bad expression) |

Do not over-defend: a breaker around a local calculator protects nothing. A write tool would need permissioning;
the capstone ships none, so the gate is proven with a test-only tool (`tests/test_defenses.py`).

## How an error becomes a category

The network tools raise typed errors, so the policy doesn't have to guess:

- `search_documents.as_failure(exc)` maps by HTTP status first (429 → `RateLimited`; 408, 425, 5xx → `TransientError`),
  then by type (`TimeoutError`, `ConnectionError`, and class names like `APITimeoutError`). Everything else, including
  401, is `PermanentError`.
- `query_sql` raises `TransientError` only for "database is locked/busy"; bad SQL and rail denials come back as text
  for the model to fix.
- Exceptions that aren't typed are treated as permanent.

## What it does not cover

- A search that returns retrieved passages that just don't answer the question. That is retrieval quality
  (KPI 4, RAGAS), not a tool failure.
- Prompt injection inside passage text. The corpus is 15 curated government PDFs, so the risk is low today; if
  uploads are ever allowed, add sanitisation.
- Backoff has no jitter yet. Breaker state lives in the API process and is shared by every request, which is what
  protects Qdrant, but it resets on restart.
