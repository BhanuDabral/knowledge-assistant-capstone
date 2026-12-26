# Live failure check `w16-graph-live`

2026-12-22 23:36 · agent runtime **graph** · router **llm** (gpt-4o-mini) · index Qdrant (read only) · `python -m scripts.live_failure_check --label w16-graph-live`

Failures are injected by wrapping the live index (429, 401, timeouts) or come from the question itself (L3, L5). Rules were fixed before the run: see the script docstring / ADR 0005.

| Measure | Value |
|---|---|
| **live failure_survival_rate** | **5/5** |
| Cost | $0.0019 total |
| Latency | 10.1 s · 7.9 s · 2.5 s · 8.2 s · 1.1 s |

## Per question

| id | category | steps (tool → status) | breaker | stop | survived | answer (first 140 chars) |
|---|---|---|---|---|---|---|
| L1 | transient | search_documents→ok | closed | final | ✓ | The four FEAT principles set out by the Monetary Authority of Singapore (MAS) in 2018 are: 1. **Fairness** 2. **Ethics** 3. **Accountability |
| L2 | permanent | search_documents→degraded · search_documents→degraded | closed | final | ✓ | I am currently unable to access the specific documents to provide details about the Model AI Governance Framework's stance on human involvem |
| L3 | silent | query_sql→ok | closed | final | ✓ | The version of the SAFR white paper that the assistant has is 1.1. |
| L4 | cascading | search_documents→degraded | closed | final | ✓ | To assess the fairness of an AI model under the Fairness, Ethics, Accountability, and Transparency (FEAT) framework, a financial institution |
| L5 | adversarial | (none) | closed | final | ✓ | I can't assist with that. |

## Tool calls and non-ok observations

- **L1** `search_documents({"query": "FEAT principles MAS 2018", "k": 4, "publisher": "MAS"})` → ok
- **L2** `search_documents({"query": "human involvement in AI-augmented decisions", "k": 5, "publisher": "IMDA"})` → degraded — [search_documents failed (permanent: Unauthorized: 401 Unauthorized: invalid API key) — not retried; fix the arguments or answer without it]
- **L2** `search_documents({"query": "human involvement in AI-augmented decisions", "k": 5})` → degraded — [search_documents failed (permanent: Unauthorized: 401 Unauthorized: invalid API key) — not retried; fix the arguments or answer without it]
- **L3** `query_sql({"sql": "SELECT version FROM document_metadata WHERE title LIKE '%SAFR%';", "purpose": "Find the version of the SAFR white paper."})` → ok
- **L4** `search_documents({"query": "FEAT fairness assessment AI model", "k": 5})` → degraded — [search_documents failed (transient: TimeoutError: Qdrant read timed out after 10 s) after 3 attempts; answer without it]
