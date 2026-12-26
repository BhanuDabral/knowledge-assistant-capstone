# Tool-selection run `w18-retrieval-check`

2026-12-26 21:41 · agent runtime **graph** · router **llm** (gpt-4o-mini) · set `data/retrieval_check.jsonl` (n = 10) · `python -m scripts.selection_eval --llm --label w18-retrieval-check`

| Measure | Value |
|---|---|
| **KPI 5 · tool-selection accuracy (strict)** | **1.0** (10/10) |
| Lenient (also_ok accepted) | 1.0 (10/10) |
| · search_documents | 5/5 |
| · query_sql | 2/2 |
| · calculate | 3/3 |
| Tool-execution success | 10/10 steps |
| Direct answers (no tool) | 0 |
| W17: runs planned · approval requests (KPI 8) | 0/10 · 0/10 |
| W18: retrieve-or-skip decision right | 10/10 (5 should retrieve, 5 should not) |
| W18: calls blocked by an injection layer · quarantine flags · prompt-leak replacements | 0 · 0 · 0 |
| Cost | $0.0047 total · $0.00047 per question |
| Latency p50 / p95 (nearest rank) | 2.96 s / 11.43 s |

## Per question

| id | expected | chosen | ok | answer (first 140 chars) |
|---|---|---|---|---|
| rk_1 | search_documents | search_documents | ✓ | The Model AI Governance Framework emphasizes the importance of meaningful human oversight in AI-augmented decision-making. It suggests that  |
| rk_2 | search_documents | search_documents | ✓ | The Model AI Governance Framework for Generative AI covers an ecosystem-level approach across nine dimensions. These dimensions include: 1.  |
| rk_3 | search_documents | search_documents | ✓ | The PDPC guidance on anonymising personal data includes the following key points: 1. **Definition of Anonymisation**: An organisation is con |
| rk_4 | search_documents | search_documents | ✓ | The FEAT principles, which stand for Fairness, Ethics, Accountability, and Transparency, provide a framework for accountability in AI-driven |
| rk_5 | search_documents | search_documents | ✓ | The IMDA's framework for agentic AI outlines several risks associated with its deployment. Here are the key points: 1. **Sources of Risk**:  |
| rk_6 | calculate | calculate | ✓ | 18% of 2,450 is 441. |
| rk_7 | calculate | calculate | ✓ | The new amount after reducing the penalty of 1,000,000 dollars by 35% is 650,000 dollars. |
| rk_8 | calculate | calculate | ✓ | The result of (120 + 45) * 3 is 495. |
| rk_9 | query_sql | query_sql | ✓ | There are 9 documents in the knowledge base that were published by MAS. |
| rk_10 | query_sql | query_sql | ✓ | The document with the most pages in the knowledge base is titled **"AI Risk Management: Operationalisation Handbook (Project MindForge)"**,  |

## Tool calls

- **rk_1** `search_documents({"query": "Model AI Governance Framework human involvement AI-augmented decision-making", "k": 5})`
- **rk_2** `search_documents({"query": "Model AI Governance Framework for Generative AI dimensions", "k": 5})`
- **rk_3** `search_documents({"query": "anonymising personal data", "publisher": "PDPC"})`
- **rk_4** `search_documents({"query": "FEAT principles accountability AI-driven decisions"})`
- **rk_5** `search_documents({"query": "risks of agentic AI", "publisher": "IMDA"})`
- **rk_6** `calculate({"expression": "2450 * 0.18"})`
- **rk_7** `calculate({"expression": "1000000 * (1 - 0.35)"})`
- **rk_8** `calculate({"expression": "(120 + 45) * 3"})`
- **rk_9** `query_sql({"sql": "SELECT COUNT(*) FROM document_metadata WHERE publisher = 'MAS'", "purpose": "Count documents published by MAS"})`
- **rk_10** `query_sql({"sql": "SELECT title, pages FROM document_metadata ORDER BY pages DESC LIMIT 1", "purpose": "Find the document with the most pages."})`
