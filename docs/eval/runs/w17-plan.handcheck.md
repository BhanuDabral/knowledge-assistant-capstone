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
