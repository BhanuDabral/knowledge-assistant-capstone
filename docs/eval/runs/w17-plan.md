# Planning run `w17-plan`

2026-12-26 18:38 · graph runtime · router **llm** · set `data/multistep_set.jsonl` (n = 6) · `python -m scripts.planning_measure --llm --label w17-plan` · rule R2 in [wk17-rules.md](../../kpi/wk17-rules.md)

| Measure | planner OFF | planner ON |
|---|---|---|
| Tool calls (total) | 13 | 15 |
| Cost (total) | $0.00401 | $0.00491 |
| Mean latency | 6.67 s | 7.77 s |
| Runs planned · mean plan length | 0 · – | 6 · 2.17 |
| Reflection-triggered retries | 1 | 1 |
| Expected numbers present (screen, not a grade) | 3/5 | 4/5 |
| Runs stopped at the cost cap | 0 | 0 |

## Per question

| id | arm | tools | plan | facts | answer (first 140 chars) |
|---|---|---|---|---|---|
| ms_1 | off | query_sql → calculate | – | ✓ | The Monetary Authority of Singapore (MAS) published 9 documents, which constitutes 60% of the 15-document corpus. |
| ms_2 | off | query_sql → calculate | – | ✓ | The document with the most pages is titled **"AI Risk Management: Operationalisation Handbook (Project MindForge)"**, which has **173 pages* |
| ms_3 | off | query_sql → query_sql → calculate | – | ✗ | In 2024, there were 3 documents published, and in 2026, there were 3 documents published as well. The sum of the documents published in both |
| ms_4 | off | search_documents → query_sql | – | ✗ | The FEAT (Fairness, Ethics, Accountability, and Transparency) Principles document states that the principles related to fairness aim to ensu |
| ms_5 | off | search_web → search_documents | – | hand | ### Latest News on the EU AI Act I couldn't retrieve the latest news on the EU AI Act as the search for current coverage returned no results |
| ms_6 | off | query_sql → calculate | – | ✓ | There are 4 documents published in 2024, which constitutes approximately 26.67% of the total 15-document corpus. |
| ms_1 | on | query_sql → calculate | query_sql → calculate | ✓ | The Monetary Authority of Singapore (MAS) published 9 documents, which constitutes 60% of the 15-document corpus. |
| ms_2 | on | query_sql → calculate | query_sql → calculate | ✓ | The document with the most pages is titled **"AI Risk Management: Operationalisation Handbook (Project MindForge)"**, which has **173 pages* |
| ms_3 | on | query_sql → query_sql → calculate | query_sql → query_sql → calculate | ✓ | There were 7 documents published in 2026 and 4 documents published in 2024. The sum of the two is 11 documents. |
| ms_4 | on | search_documents → query_sql → query_sql | search_documents → query_sql | ✗ | The FEAT principles document states that the principles related to fairness aim to ensure that AIDA-driven decisions do not systematically d |
| ms_5 | on | search_web → search_documents | search_web → search_documents | hand | ### Latest News on the EU AI Act I was unable to retrieve the latest news on the EU AI Act as the web search feature is currently offline. Y |
| ms_6 | on | query_sql → query_sql → calculate | query_sql → calculate | ✓ | There are 4 documents published in 2024, which constitutes approximately 26.67% of the total 15-document corpus. |

## Hand-check (2026-12-26, against data/document_metadata.csv and the retrieved chunk ids)

Strict: every part of the question must be right. Web search ran on the offline fixture in both arms (no
TAVILY_API_KEY), and both arms said so, so ms_5 is graded on its document part.

| id | planner OFF | planner ON | note |
|---|---|---|---|
| ms_1 | ✓ 9 · 60% | ✓ | |
| ms_2 | ✓ 173 · 19.79% | ✓ | |
| ms_3 | ✗ "3 + 3 = 6" | ✓ 7 + 4 = 11 | OFF: `YEAR()` failed (reflection retry fired), then a mis-filtered query. ON: one count per year, as planned |
| ms_4 | ✗ year 2022 | ✗ year 2022 | both retrieved Veritas 3A (2022), not the FEAT principles (2018); ON's `LIKE '%FEAT Principles%'` returned 0 rows, reflection retried, and the retry matched the wrong document |
| ms_5 | ✓ GenAI framework chunks | ✗ | ON retrieved the Agentic AI framework and credited it to the GenAI framework |
| ms_6 | ✓ 4 · 26.67% | ✓ | |
| **correct** | **4/6** | **4/6** | |

**Rule R2: pass (4 ≥ 4), weak evidence.** The plan fixed ms_3 and lost ms_5, where the cause looks like retrieval
variance. n = 6. The planner adds +$0.0009 (+22 %) and +1.1 s per multi-step question. It stays on `auto`, which
plans only multi-tool questions (0 of the 20 KPI-5 questions).

**Found on the way (carried to W18):** in 3 of 12 answers, the model shortened chunk ids (`[7:31]`, `chunks: c602, c4`,
`[100:c602]`). The W14 cited-id guard matches only full ids, so these unverifiable citations pass through unflagged.
