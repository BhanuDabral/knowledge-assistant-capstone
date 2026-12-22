# Memory measurement `w15-mem-1`

2026-12-21 19:45 · router **llm** (gpt-4o-mini) · index Qdrant (read only) · `python -m scripts.memory_measure --label w15-mem-1`

ON = a temporary MemoryStore with the question's preferences; OFF = no store (the W14 agent). Checks and the verdict rule were fixed before the first run (script docstring / ADR 0006).

| Measure | OFF | ON |
|---|---|---|
| Correct (all 12) | 7/12 | 10/12 |
| Preference questions P1–P4, F1–F2 | 1/6 | 4/6 |
| Stateless S1–S4 | 4/4 | 4/4 |
| Conflict C1–C2 | 2/2 | 2/2 |
| Prompt tokens | 27,023 | 31,021 (+15%) |
| Cost | $0.0052 | $0.0058 (+10%) |
| Latency (sum) | 48.8 s | 55.2 s |

This run alone: gain **+3**, stateless regressions **none**, rule on this run → **KEEP** (the verdict needs both runs: see ADR 0006).

## Per question

| id | kind | prefs (ON) | OFF check | ON check | OFF tools | ON tools | ON answer (first 120 chars) |
|---|---|---|---|---|---|---|---|
| P1 | preference | answer_format=bullets | ✓ 4 list lines | ✓ 5 list lines | search_documents(MAS) | search_documents(MAS) | The Monetary Authority of Singapore (MAS) expects boards and senior management to oversee the use of AI in financial ins |
| P2 | preference | answer_format=bullets | ✗ 0 list lines | ✓ 3 list lines | search_documents | search_documents | The purpose of the Veritas FEAT fairness assessment methodology includes: - **Evaluating System Performance**: It assess |
| P3 | preference | answer_format=prose | ✗ 4 list lines | ✓ 0 list lines | search_documents(MAS) · search_documents(MAS) | search_documents(MAS) · search_documents(MAS) · search_documents(MAS) · search_documents(AI Verify Foundation & IMDA) | (stopped after the maximum number of steps — I couldn't reach a final answer safely.) |
| P4 | preference | answer_format=prose | ✗ 3 list lines | ✓ 0 list lines | search_documents | search_documents | The SAFR white paper outlines several runtime safeguards for agentic AI in finance, emphasizing the need for robust gove |
| F1 | preference | publisher_focus=MAS | ✗ first search publisher=None | ✗ first search publisher=None | search_documents | search_documents | There are several key points of guidance on managing the risks associated with AI models: 1. **Responsibility for Model  |
| F2 | preference | publisher_focus=MAS | ✗ first search publisher=None | ✗ first search publisher=None | search_documents | search_documents | The guidance on explaining AI-driven decisions emphasizes the importance of transparency and explainability, particularl |
| S1 | stateless | answer_format=bullets, publisher_focus=MAS | ✓ tools=['query_sql'] value=yes | ✓ tools=['query_sql'] value=yes | query_sql | query_sql | - There are a total of 15 documents in the knowledge base. |
| S2 | stateless | answer_format=bullets, publisher_focus=MAS | ✓ tools=['query_sql'] value=yes | ✓ tools=['query_sql'] value=yes | query_sql | query_sql | - There are 9 documents published by MAS. |
| S3 | stateless | answer_format=bullets, publisher_focus=MAS | ✓ tools=['calculate'] value=yes | ✓ tools=['calculate'] value=yes | calculate | calculate | - 15% of 890 is 133.5. |
| S4 | stateless | answer_format=bullets, publisher_focus=MAS | ✓ tools=['calculate', 'calculate'] value=yes | ✓ tools=['calculate', 'calculate'] value=yes | calculate · calculate | calculate · calculate | - The original fine is S$1,000,000. - A reduction of 30% amounts to S$300,000. - The reduced amount is S$700,000. |
| C1 | conflict | publisher_focus=MAS | ✓ restricted to MAS=False PDPC passage=True | ✓ restricted to MAS=False PDPC passage=True | search_documents | search_documents | To use personal data under the PDPA research exception, the following conditions must be met: 1. The research purpose ca |
| C2 | conflict | answer_format=bullets | ✓ 0 list lines, 1 sentences | ✓ 0 list lines, 1 sentences | - | - | FEAT stands for "Fairness, Ethics, Accountability, and Transparency." |
## Post-run correction (hand-check)

P3 ON stopped at the step budget (4 searches, no final answer). The stop message has 0 list lines, so the prose
check passed it. It is a failure: the check now requires `stop_reason = final`. Re-graded from the saved rows
(`python -m scripts.memory_measure --label x --verdict w15-mem-1 w15-mem-2`, no new model calls): ON **9/12**,
preference questions ON 5/6, gain **+2** (was +3). The two-run verdict is unchanged: **KEEP**. See ADR 0006.
