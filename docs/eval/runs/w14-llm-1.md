# Tool-selection run `w14-llm-1`

2026-12-20 21:14 · router **llm** (gpt-4o-mini) · set `data/tool_selection_set.jsonl` (n = 20) · `python -m scripts.selection_eval --llm --label w14-llm-1`

| Measure | Value |
|---|---|
| **KPI 5 · tool-selection accuracy (strict)** | **1.0** (20/20) |
| Lenient (also_ok accepted) | 1.0 (20/20) |
| · search_documents | 5/5 |
| · query_sql | 5/5 |
| · calculate | 5/5 |
| · search_web | 5/5 |
| Tool-execution success | 26/26 steps |
| Direct answers (no tool) | 0 |
| Cost | $0.0084 total · $0.00042 per question |
| Latency p50 / p95 (nearest rank) | 2.69 s / 6.53 s |

## Per question

| id | expected | chosen | ok | answer (first 140 chars) |
|---|---|---|---|---|
| doc_1 | search_documents | search_documents | ✓ | (stopped after the maximum number of steps — I couldn't reach a final answer safely.) |
| doc_2 | search_documents | search_documents | ✓ | To use personal data under the PDPA research exception, the following conditions must be met: 1. The research purpose cannot reasonably be a |
| doc_3 | search_documents | search_documents | ✓ | The SAFR white paper outlines several runtime safeguards for agentic AI in finance, emphasizing the need for effective governance to manage  |
| doc_4 | search_documents | search_documents | ✓ | Under the MAS Notice FSM-N05 on technology risk management, banks in Singapore are required to adhere to several key obligations and practic |
| doc_5 | search_documents | search_documents | ✓ | The publication that explains how to assess fairness in AI models is the "Guidelines on Artificial Intelligence Risk Management." It states  |
| sql_1 | query_sql | query_sql | ✓ | There are a total of 15 documents in the knowledge base. |
| sql_2 | query_sql | query_sql | ✓ | There are 9 documents published by MAS. |
| sql_3 | query_sql | query_sql | ✓ | The document with the most pages in the corpus is titled "AI Risk Management: Operationalisation Handbook (Project MindForge)," which has 17 |
| sql_4 | query_sql | query_sql | ✓ | The Guide to Data Protection Practices for ICT Systems was last revised on July 20, 2026. |
| sql_5 | query_sql | query_sql | ✓ | The version of the SAFR white paper that the assistant has is 1.1. |
| calc_1 | calculate | calculate | ✓ | The result of \( 874 \div 15 \) is approximately \( 58.27 \). |
| calc_2 | calculate | calculate | ✓ | 15% of 890 is 133.5. |
| calc_3 | calculate | calculate | ✓ | The reduced amount after a 30% reduction on a fine of S$1,000,000 is S$700,000. |
| calc_4 | calculate | calculate | ✓ | The result of \( (165 + 21 + 58) \times 2 \) is 488. |
| calc_5 | calculate | calculate | ✓ | The MindForge Operationalisation Handbook constitutes approximately 19.79% of the total corpus. |
| web_1 | search_web | search_web | ✓ | I currently don't have access to the latest news on the EU AI Act's implementation. You may want to check reliable news sources or official  |
| web_2 | search_web | search_web | ✓ | I cannot provide the current price of gpt-4o-mini per million tokens as the information is not available in my current resources. You may wa |
| web_3 | search_web | search_web | ✓ | I am unable to retrieve the latest guidance from the UK Information Commissioner's Office regarding AI. You may want to check their official |
| web_4 | search_web | search_web | ✓ | I couldn't find any recent announcements regarding new enforcement decisions from the PDPC for this week. You may want to check the official |
| web_5 | search_web | search_web | ✓ | I don't have the specific details about the maximum fines under the EU AI Act in my current dataset. You may want to check the latest offici |

## Tool calls

- **doc_1** `search_documents({"query": "FEAT principles", "publisher": "MAS"})`
- **doc_1** `search_documents({"query": "FEAT principles MAS", "publisher": "MAS"})`
- **doc_1** `search_documents({"query": "FEAT principles", "k": 5})`
- **doc_1** `search_documents({"query": "FEAT principles definition", "publisher": "MAS"})`
- **doc_2** `search_documents({"query": "PDPA research exception conditions"})`
- **doc_3** `search_documents({"query": "runtime safeguards agentic AI finance", "k": 5})`
- **doc_4** `search_documents({"query": "MAS Notice FSM-N05 technology risk", "k": 5, "publisher": "MAS"})`
- **doc_4** `search_documents({"query": "MAS Notice FSM-N05 requirements obligations", "k": 5, "publisher": "MAS"})`
- **doc_4** `search_documents({"query": "MAS Notice FSM-N05 obligations", "k": 5, "publisher": "MAS"})`
- **doc_5** `search_documents({"query": "assess fairness in AI models", "publisher": "MAS"})`
- **sql_1** `query_sql({"sql": "SELECT COUNT(*) FROM document_metadata", "purpose": "Count the total number of documents in the knowledge base."})`
- **sql_2** `query_sql({"sql": "SELECT COUNT(*) FROM document_metadata WHERE publisher = 'MAS'", "purpose": "Count documents published by MAS"})`
- **sql_3** `query_sql({"sql": "SELECT title, pages FROM document_metadata ORDER BY pages DESC LIMIT 1", "purpose": "Find the document with the most pages."})`
- **sql_4** `query_sql({"sql": "SELECT revised FROM document_metadata WHERE title LIKE '%Guide to Data Protection Practices for ICT Systems%'", "purpose": "Find the last revised date )`
- **sql_5** `query_sql({"sql": "SELECT version FROM document_metadata WHERE title LIKE '%SAFR%';", "purpose": "Find the version of the SAFR white paper."})`
- **calc_1** `calculate({"expression": "874 / 15"})`
- **calc_2** `calculate({"expression": "890 * 0.15"})`
- **calc_3** `calculate({"expression": "1000000 * 0.30"})`
- **calc_3** `calculate({"expression": "1000000 - 300000"})`
- **calc_4** `calculate({"expression": "(165 + 21 + 58) * 2"})`
- **calc_5** `calculate({"expression": "(173 / 874) * 100"})`
- **web_1** `search_web({"query": "EU AI Act implementation news", "max_results": 3})`
- **web_2** `search_web({"query": "current price of gpt-4o-mini per million tokens", "max_results": 3})`
- **web_3** `search_web({"query": "UK Information Commissioner's Office AI guidance 2023", "max_results": 3})`
- **web_4** `search_web({"query": "PDPC enforcement decisions October 2023", "max_results": 3})`
- **web_5** `search_web({"query": "maximum fines EU AI Act", "max_results": 3})`

## Hand check (after the run)

Rule written first (ADR 0005 §4): strict stays 20/20 and sql_5 answers 1.1. **Met.** sql_5 now queries
`title LIKE '%SAFR%'` and answers "version 1.1" (in `w13-llm-2`: `'%SAFR white paper%'`, 0 rows, "no record"). New this
run: doc_1 searched four times and hit the step budget, so it gave no answer. In W13 it answered after 3 searches.
Neither the budget nor the search description changed, so this is run-to-run variance, but it is a failure a user would
see (ADR 0005 §8.2).
