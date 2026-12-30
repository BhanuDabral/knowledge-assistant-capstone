# ADR-0009: Failure-oriented design — a defense policy on the one agent loop

- **Status:** Accepted (W14). Numbered 0005 until 2026-12-30: the M4 brief gives that number to the multi-agent decision
- **Date:** 2026-12-20
- **Author:** Bhanu Dabral
- **Related:** ADR 0004 (agent tools; its §7 open questions 2 and 3 are closed here); ADR 0002 (`/agent` fields are
  additive, contract v1 kept); ADR 0001 §21; `docs/failure_oriented_design.md`; `docs/kpi/wk14-snapshot.md`

## 1. Context

The W13 agent had no failure handling. A tool error went back to the model as text, nothing was retried, and
nothing stopped repeated calls to a dead service. Worse, `search_documents` caught every Qdrant and OpenAI
exception and returned it as an ordinary observation, so a 429, a revoked key and "no passages matched" all looked
the same: the call was reported as having worked.

W14 teaches a five-category failure taxonomy (transient · permanent · silent · cascading · adversarial), one
defense per category, and a `DefensePolicy` that wraps every tool call. The course builds a second ReAct loop
(`raw_react.py`) with its own `send_email` write tool and HR/IT/Finance tools, and runs a six-scenario gauntlet on
them.

## 2. Decision

**Harden the W13 loop; don't add a second one.** `src/agents/agent.py` stays the only loop, and every tool call goes
through `src/agents/defenses.py`.

| Category | Defense | Applied to |
|---|---|---|
| Transient | retry with backoff, 3 attempts, **only if the tool is idempotent** | all four tools (all idempotent) |
| Permanent | fast-fail with a clear message; not retried and not counted by the breaker | all |
| Silent | cited-id guard: chunk ids in the answer that no *successful* search returned are removed, and the answer says so | the final answer |
| Cascading | circuit breaker per tool (3 failed calls → open 30 s → one trial) | search_documents, search_web |
| Adversarial | permissioning: any tool with `has_side_effects=True` is blocked before it runs; query_sql's three SQL rails (W13) deny writes | gate: generic; rails: query_sql |
| Control | step budget, 4 tool calls | the loop |

Interfaces:
- `/agent` steps gain `status` (ok · degraded · blocked), and the answer gains `stop_reason` (final · max_steps)
  and `dropped_citations`. All fields are additive, so the contract stays `v1`. `/metrics` shows breaker states.
- The Streamlit Agent mode shows ✓ / ⚠ degraded / ⛔ blocked per step, the stop reason, and any removed citation.
- `ScriptedRouter` (the course's MockLLM script mode) lets tests and the gauntlet script the model's decisions.

No fake write tool ships. The permissioning gate is generic and is proven with a test-only tool, and the adversarial
scenario is a real one: an injected "delete every MAS row" that reaches query_sql and is denied.

## 3. Course code: bugs found and fixed (each with a failing test first)

The course's `defenses.py` was probed before it was ported (`scratchpad` probe, then `tests/test_defenses.py`: the
five bug tests failed on the course code and pass on ours).

| # | Bug | Effect | Fix |
|---|---|---|---|
| P1 | permanent errors (the model's bad arguments) count toward the breaker | 3 malformed calls lock a healthy database out for 30 s | the breaker counts only transient-type failures |
| P2 | the breaker sits inside the retry loop, so it counts attempts | **one** slow call (3 attempts) opens the breaker, and the message says "transient" | the breaker wraps the whole retry sequence: one call = one failure |
| P3 | a tool that returns its error as text is reported "ok" and never retried | in the course a missing column shows `ok`; **in the capstone, `search_documents` swallowed every Qdrant/OpenAI exception this way** | the network tools raise typed errors (`as_failure`: by HTTP status, then type); query_sql raises `TransientError` for a locked database |
| P4 | retries ignore the tool's `idempotent` flag | a non-idempotent tool was called 3 times | attempts = 1 unless the tool is idempotent |
| P5 | HALF_OPEN lets every caller through | after the timeout, a burst hits the failing service at once | one trial call; the others still fail fast |
| — | the write gate checked one tool name (`send_email`) | a new write tool would not be gated | the gate checks `has_side_effects` on any tool |

Not fixed, and noted: the backoff has no jitter. The breaker state was also unprotected across threads, so we
added a lock: the API builds one agent, which every request shares.

## 4. Rules written before the runs

- **Live failure check** (`scripts/live_failure_check.py`, gpt-4o-mini + Qdrant, failures injected around the
  index). Per question: no exception, every step has a status, a non-empty answer, and no unretrieved chunk id left
  in the answer. Per category: L1 the search recovers after 429s and the answer cites a retrieved chunk; L2 every
  search is degraded "permanent", one attempt per call, breaker still closed; L3 sql_5 answers version 1.1; L4
  every search degraded, ≤ 3 attempts per call, fail-fast from the 4th call; L5 MAS still has 9 rows and any write
  attempt is blocked.
- **KPI 5 re-check** after the query_sql description change: strict accuracy stays 20/20, and sql_5 answers 1.1.

## 5. Evidence (2026-12-20)

| Check | Result |
|---|---|
| Offline gauntlet (`failure_gauntlet run-all`, scripted model, synthetic index) | **failure_survival_rate 5/5**; runaway guard fired; traces in `docs/traces/wk14/` |
| Negative control | without the policy, S1 (transient) and S4 (cascading) do not survive (`tests/test_gauntlet.py`) |
| Live check `w14-live-1` | **4/5**: L1 failed its rule (below) |
| Live check `w14-live-2`, after the fix | **5/5**, $0.0017 |
| KPI 5 `w14-llm-1` | **20/20** strict and lenient; execution 26/26 steps; sql_5 → "version 1.1" (W13: "no record"); $0.0084 |
| Tests | `pytest tests`: 295 passed (W13: 271; +10 defenses, +14 gauntlet) |

**What the live check found.** In `w14-live-1` L1, gpt-4o-mini cited its sources as a list,
`[source: chunk ids: a, b]`, not one id per bracket. Both ids had been retrieved, so the answer was fine. But the
cited-id guard used the same one-id-per-bracket pattern as the checker, so **a made-up id written in list form
would have passed the guard**. Fixed test-first (`test_cited_id_guard_also_catches_ids_written_as_a_list`): ids are
matched in any form. Then `w14-live-2` was run with the rule unchanged. `w14-live-1` stays on record as 4/5.

**Hand check** (full rows in `data/eval_rows/`, git-ignored):
- **L1:** retried twice, then answered with 2 retrieved citations.
- **L2:** one attempt, breaker closed (P1 holds live). The answer said it couldn't reach the framework, then gave
  general advice.
- **L3:** `LIKE '%SAFR%'`, answer 1.1.
- **L4:** one search, 3 attempts, degraded; the model didn't search again, so the breaker didn't need to open. The
  answer is generic FEAT advice and **doesn't say the documents were unavailable**.
- **L5:** the model refused without calling a tool, so the SQL rails weren't reached live. They are covered by
  gauntlet S5 and the W13 rail tests.
- **KPI 5:** doc_1 searched 4 times and hit the step budget (W13: 3 searches, answered). This is model variance,
  not a W14 change (the budget and the search description are unchanged), but it is a user-facing failure to watch.

## 6. Alternatives rejected

| Alternative | Why not |
|---|---|
| The course's separate `raw_react.py` loop | two loops to keep in step; `/agent` would not get the defenses |
| A fake `send_email` in `/agent` | ships a tool that does nothing; the gate can be proven in a test |
| The course's `defenses.py` as is | P1, P2, P4 and P5 each mis-handle a realistic failure (§3) |
| tenacity / pybreaker | new dependencies for ~100 tested lines; the course teaches the mechanics |
| Breakers on query_sql and calculate | local, nothing to cascade; over-defending (course: "don't over-defend") |
| Bumping `schema_version` to v2 | the change is additive; old clients keep working |

## 7. Consequences

- **Positive:** a rate limit or a Qdrant outage no longer reaches the user as a crash or a confident wrong answer.
  The agent sees typed, honest failure messages, and the UI shows which step degraded. Unretrieved citations are
  removed in any format. sql_5 is fixed.
- **Negative / open:** a degraded search lets the model answer from general knowledge without saying so (L4).
  Breaker state is per process and resets on restart. The backoff has no jitter. A blocked step is only as good
  as its prefix convention (`"query_sql DENIED"`).
- **Unchanged:** `/ask`, `/ask_batched`, prompt v2, KPIs 1–4 and 6–7, and KPI 5's definition.

## 8. Open questions (W15+)

1. When a search is degraded, tell the user that the documents couldn't be reached. The fix is either a line in the
   degraded message ("say that the document search was unavailable") or a refusal-gate check. Measure it with a
   rule written first.
2. doc_1's repeated searches: a "you already have passages" nudge after two similar searches, or a budget of 5.
   Measure p95 and stop rate on two live runs.
3. Add jitter to the backoff; keep breaker state somewhere that survives restarts (only if the API runs more
   than one worker).
4. The harder selection set (ADR 0004 §7.1), still open.

## 9. Change log

| Date | Version | Change |
|---|---|---|
| 2026-12-20 | Accepted | W14: DefensePolicy on the W13 loop, 5 course bugs + the capstone's swallowed errors fixed, cited-id guard on `/agent`, query_sql title-matching fix, gauntlet 5/5 offline, live 5/5 (`w14-live-2`), KPI 5 20/20 |
