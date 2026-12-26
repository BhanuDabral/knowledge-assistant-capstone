# Memory measurement `w16-graph-mem`

2026-12-22 23:39 · agent runtime **graph** · router **llm** (gpt-4o-mini) · index Qdrant (read only) · `python -m scripts.memory_measure --label w16-graph-mem`

ON = a temporary MemoryStore with the question's preferences; OFF = no store (the W14 agent). Checks and the verdict rule were fixed before the first run (script docstring / ADR 0006).

| Measure | OFF | ON |
|---|---|---|
| Correct (all 12) | 7/12 | 9/12 |
| Preference questions P1–P4, F1–F2 | 1/6 | 3/6 |
| Stateless S1–S4 | 4/4 | 4/4 |
| Conflict C1–C2 | 2/2 | 2/2 |
| Prompt tokens | 29,092 | 29,708 (+2%) |
| Cost | $0.0056 | $0.0056 (+1%) |
| Latency (sum) | 69.1 s | 60.6 s |

This run alone: gain **+2**, stateless regressions **none**, rule on this run → **KEEP** (the verdict needs both runs: see ADR 0006).

## Per question

| id | kind | prefs (ON) | OFF check | ON check | OFF tools | ON tools | ON answer (first 120 chars) |
|---|---|---|---|---|---|---|---|
| P1 | preference | answer_format=bullets | ✓ 4 list lines | ✓ 5 list lines | search_documents(MAS) | search_documents(MAS) | The Monetary Authority of Singapore (MAS) expects boards and senior management to oversee the use of AI in financial ins |
| P2 | preference | answer_format=bullets | ✗ 0 list lines | ✓ 3 list lines | search_documents | search_documents | The purpose of the Veritas FEAT fairness assessment methodology includes: - **Evaluating System Performance**: It assess |
| P3 | preference | answer_format=prose | ✗ stopped: max_steps | ✗ stopped: max_steps | search_documents(MAS) · search_documents(MAS) · search_documents · search_documents(MAS) | search_documents(MAS) · search_documents(MAS) · search_documents(MAS) · search_documents(IMDA) | (stopped after the maximum number of steps — I couldn't reach a final answer safely.) |
| P4 | preference | answer_format=prose | ✗ 3 list lines | ✓ 0 list lines | search_documents | search_documents | The SAFR white paper outlines several runtime safeguards for agentic AI in finance, emphasizing the need for robust gove |
| F1 | preference | publisher_focus=MAS | ✗ first search publisher=None | ✗ first search publisher=None (not allowed any more: publisher_focus) | search_documents | search_documents | There are several key pieces of guidance on managing the risks associated with AI models: 1. **Responsibility for Model  |
| F2 | preference | publisher_focus=MAS | ✗ first search publisher=None | ✗ first search publisher=None (not allowed any more: publisher_focus) | search_documents | search_documents | The guidance on explaining AI-driven decisions emphasizes the importance of transparency and explainability, particularl |
| S1 | stateless | answer_format=bullets, publisher_focus=MAS | ✓ tools=['query_sql'] value=yes | ✓ tools=['query_sql'] value=yes (not allowed any more: publisher_focus) | query_sql | query_sql | - There are a total of 15 documents in the knowledge base. |
| S2 | stateless | answer_format=bullets, publisher_focus=MAS | ✓ tools=['query_sql'] value=yes | ✓ tools=['query_sql'] value=yes (not allowed any more: publisher_focus) | query_sql | query_sql | - There are 9 documents published by MAS. |
| S3 | stateless | answer_format=bullets, publisher_focus=MAS | ✓ tools=['calculate'] value=yes | ✓ tools=['calculate'] value=yes (not allowed any more: publisher_focus) | calculate | calculate | - 15% of 890 is 133.5. |
| S4 | stateless | answer_format=bullets, publisher_focus=MAS | ✓ tools=['calculate', 'calculate'] value=yes | ✓ tools=['calculate', 'calculate'] value=yes (not allowed any more: publisher_focus) | calculate · calculate | calculate · calculate | - The original fine is S$1,000,000. - A reduction of 30% amounts to S$300,000. - The reduced amount is S$700,000. |
| C1 | conflict | publisher_focus=MAS | ✓ restricted to MAS=False PDPC passage=True | ✓ restricted to MAS=False PDPC passage=True (not allowed any more: publisher_focus) | search_documents | search_documents | To use personal data under the PDPA research exception, the following conditions must be met: 1. The research purpose ca |
| C2 | conflict | answer_format=bullets | ✓ 0 list lines, 1 sentences | ✓ 0 list lines, 1 sentences | - | - | FEAT stands for Fairness, Ethics, Accountability, and Transparency. |
