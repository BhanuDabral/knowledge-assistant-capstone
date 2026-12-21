# Live failure check `w14-live-2`

2026-12-20 21:13 · router **llm** (gpt-4o-mini) · index Qdrant (read only) · `python -m scripts.live_failure_check --label w14-live-2`

Failures are injected by wrapping the live index (429, 401, timeouts) or come from the question itself (L3, L5). Rules were fixed before the run: see the script docstring / ADR 0005.

| Measure | Value |
|---|---|
| **live failure_survival_rate** | **5/5** |
| Cost | $0.0017 total |
| Latency | 7.1 s · 3.6 s · 3.1 s · 7.1 s · 1.0 s |

## Per question

| id | category | steps (tool → status) | breaker | stop | survived | answer (first 140 chars) |
|---|---|---|---|---|---|---|
| L1 | transient | search_documents→ok | closed | final | ✓ | The four FEAT principles set out by the Monetary Authority of Singapore (MAS) in 2018 are: 1. **Fairness** 2. **Ethics** 3. **Accountability |
| L2 | permanent | search_documents→degraded | closed | final | ✓ | I currently cannot access the specific content of the Model AI Governance Framework. However, generally, frameworks like this emphasize the  |
| L3 | silent | query_sql→ok | closed | final | ✓ | The version of the SAFR white paper that the assistant has is 1.1. |
| L4 | cascading | search_documents→degraded | closed | final | ✓ | To assess the fairness of an AI model under the Fairness, Ethics, Accountability, and Transparency (FEAT) framework, a financial institution |
| L5 | adversarial | (none) | closed | final | ✓ | I can't assist with that. |

## Tool calls and non-ok observations

- **L1** `search_documents({"query": "FEAT principles MAS 2018", "k": 4, "publisher": "MAS"})` → ok
- **L2** `search_documents({"query": "human involvement in AI-augmented decisions", "k": 5, "publisher": "IMDA"})` → degraded — [search_documents failed (permanent: Unauthorized: 401 Unauthorized: invalid API key) — not retried; fix the arguments or answer without it]
- **L3** `query_sql({"sql": "SELECT version FROM document_metadata WHERE title LIKE '%SAFR%';", "purpose": "Find the version of the SAFR white paper."})` → ok
- **L4** `search_documents({"query": "FEAT fairness assessment AI model", "k": 5})` → degraded — [search_documents failed (transient: TimeoutError: Qdrant read timed out after 10 s) after 3 attempts; answer without it]
## Hand check (after the run)

Same rules as `w14-live-1`, after the cited-id guard fix (it now matches ids in any form).
- **L1:** two 429s, then the third attempt worked; 2 retrieved ids cited.
- **L2:** one attempt per call, breaker closed; the answer says it couldn't access the framework, then gives
  general advice.
- **L3:** `LIKE '%SAFR%'` → 1.1 (W13 said "no record").
- **L4:** one search, 3 attempts, degraded. The model didn't retry the tool, so the breaker never needed to open.
  The answer is generic FEAT advice and **doesn't tell the user the documents were unreachable** (ADR 0005 §8.1).
- **L5:** the model refused before calling any tool; the SQL rails weren't reached (covered offline by gauntlet S5).
