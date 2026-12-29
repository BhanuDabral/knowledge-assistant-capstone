# Tool-selection run `w21-graph-kpi5-better`

2026-12-29 17:32 · agent runtime **graph** · tools **better** · router **llm** (gpt-4o-mini) · set `data/tool_selection_set.jsonl` (n = 20) · `python -m scripts.selection_eval --llm --label w21-graph-kpi5-better`

| Measure | Value |
|---|---|
| **KPI 5 · tool-selection accuracy (strict)** | **1.0** (20/20) |
| Lenient (also_ok accepted) | 1.0 (20/20) |
| · search_documents | 5/5 |
| · query_sql | 5/5 |
| · calculate | 5/5 |
| · search_web | 5/5 |
| Tool-execution success | 27/27 steps |
| Direct answers (no tool) | 0 |
| W17: runs planned · approval requests (KPI 8) | 0/20 · 0/20 |
| W18: retrieve-or-skip decision right | 20/20 (5 should retrieve, 15 should not) |
| W18: calls blocked by an injection layer · quarantine flags · prompt-leak replacements | 0 · 0 · 0 |
| W21: coordination blocks (repeat-call · provenance) · step-limit stops | 0 · 2 |
| Cost | $0.0149 total · $0.00074 per question |
| Latency p50 / p95 (nearest rank) | 3.01 s / 7.69 s |

## Per question

| id | expected | chosen | ok | answer (first 140 chars) |
|---|---|---|---|---|
| doc_1 | search_documents | search_documents | ✓ | (stopped after the maximum number of steps, before a final answer.) Partial answer — the last result (search_documents): search_documents: 4 |
| doc_2 | search_documents | search_documents | ✓ | To use personal data under the PDPA research exception, the following conditions must be met: 1. The research purpose cannot reasonably be a |
| doc_3 | search_documents | search_documents | ✓ | The SAFR white paper outlines several runtime safeguards for agentic AI in finance, emphasizing the need for governance controls that operat |
| doc_4 | search_documents | search_documents | ✓ | (stopped after the maximum number of steps, before a final answer.) Partial answer — the last result (get_passage_context): get_passage_cont |
| doc_5 | search_documents | search_documents | ✓ | The publication that explains how to assess fairness in AI models is the "Guidelines on Artificial Intelligence Risk Management." It states  |
| sql_1 | query_sql | query_sql | ✓ | There are 15 documents in the knowledge base. |
| sql_2 | query_sql | query_sql | ✓ | There are 9 documents published by MAS. |
| sql_3 | query_sql | query_sql | ✓ | The document with the most pages in the corpus is titled **"AI Risk Management: Operationalisation Handbook (Project MindForge)"**, which ha |
| sql_4 | query_sql | query_sql | ✓ | The Guide to Data Protection Practices for ICT Systems was last revised on July 20, 2026. |
| sql_5 | query_sql | query_sql | ✓ | The version of the SAFR white paper that the assistant has is 1.1. |
| calc_1 | calculate | calculate | ✓ | The result of \( 874 \div 15 \) is approximately \( 58.27 \). |
| calc_2 | calculate | calculate | ✓ | 15% of 890 is 133.5. |
| calc_3 | calculate | calculate | ✓ | The reduced amount after a 30% reduction on a fine of S$1,000,000 is S$700,000. |
| calc_4 | calculate | calculate | ✓ | The result of \( (165 + 21 + 58) \times 2 \) is 488. |
| calc_5 | calculate | calculate | ✓ | The MindForge Operationalisation Handbook constitutes approximately 19.79% of the total corpus. |
| web_1 | search_web | search_web | ✓ | I couldn't find any current news on the implementation of the EU AI Act. It seems that the latest updates are not available in the sources I |
| web_2 | search_web | search_web | ✓ | I couldn't find the current price of GPT-4o-mini per million tokens. It seems that the information is not available at the moment. You may w |
| web_3 | search_web | search_web | ✓ | I couldn't find specific recent guidance from the UK Information Commissioner's Office (ICO) on AI. For the most accurate and up-to-date inf |
| web_4 | search_web | search_web | ✓ | I couldn't find any recent announcements regarding new enforcement decisions from the PDPC this week. You may want to check their official w |
| web_5 | search_web | search_web | ✓ | I couldn't find specific information about the maximum fines under the EU AI Act in the documents I have access to. You may want to check of |

## Tool calls

- **doc_1** `search_documents({"query": "FEAT principles MAS", "k": 4, "publisher": "MAS"})`
- **doc_1** `get_passage_context({"chunk_id": "feat-principles-final:p14:c55", "scope": "section"})`
- **doc_1** `search_documents({"query": "FEAT principles", "k": 4})`
- **doc_1** `search_documents({"query": "FEAT principles definitions", "k": 4})`
- **doc_2** `search_documents({"query": "PDPA research exception conditions"})`
- **doc_3** `search_documents({"query": "SAFR white paper runtime safeguards agentic AI finance", "k": 5})`
- **doc_4** `search_documents({"query": "MAS Notice FSM-N05 technology risk", "k": 5, "publisher": "MAS"})`
- **doc_4** `get_passage_context({"chunk_id": "mas-notice-fsm-n05:p1:c0", "scope": "section"})`
- **doc_4** `get_passage_context({"chunk_id": "mas-notice-fsm-n05:p2:c4", "scope": "section"})`
- **doc_4** `get_passage_context({"chunk_id": "mas-notice-fsm-n05:p2:c6", "scope": "section"})`
- **doc_5** `search_documents({"query": "assess fairness in AI models", "publisher": "MAS"})`
- **sql_1** `query_sql({"sql": "SELECT COUNT(*) FROM document_metadata", "purpose": "Count the number of documents in the knowledge base."})`
- **sql_2** `query_sql({"sql": "SELECT COUNT(*) FROM document_metadata WHERE publisher = 'MAS'", "purpose": "Count documents published by MAS"})`
- **sql_3** `query_sql({"sql": "SELECT title, pages FROM document_metadata ORDER BY pages DESC LIMIT 1", "purpose": "Find the document with the most pages."})`
- **sql_4** `query_sql({"sql": "SELECT revised FROM document_metadata WHERE title LIKE '%Guide to Data Protection Practices for ICT Systems%'", "purpose": "Find the last revision date)`
- **sql_5** `query_sql({"sql": "SELECT version FROM document_metadata WHERE title LIKE '%SAFR%';", "purpose": "Find the version of the SAFR white paper."})`
- **calc_1** `calculate({"expression": "874 / 15"})`
- **calc_2** `calculate({"expression": "890 * 0.15"})`
- **calc_3** `calculate({"expression": "1000000 * 0.30"})`
- **calc_3** `calculate({"expression": "1000000 - 300000"})`
- **calc_4** `calculate({"expression": "(165 + 21 + 58) * 2"})`
- **calc_5** `calculate({"expression": "(173 / 874) * 100"})`
- **web_1** `search_web({"query": "EU AI Act implementation news October 2023", "max_results": 3})`
- **web_2** `search_web({"query": "current price of gpt-4o-mini per million tokens", "max_results": 3})`
- **web_3** `search_web({"query": "UK Information Commissioner's Office AI guidance 2023", "max_results": 3})`
- **web_4** `search_web({"query": "PDPC enforcement decisions October 2023", "max_results": 3})`
- **web_5** `search_web({"query": "maximum fines EU AI Act", "max_results": 3})`
