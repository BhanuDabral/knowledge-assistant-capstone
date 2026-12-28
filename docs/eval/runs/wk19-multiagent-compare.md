# W19 — single agent vs supervisor + workers, on the capstone's own traces (2026-12-29)

`python -m scripts.multiagent_compare` · $0 (stored rows, no model calls) · method: W19 Notebook 1's call count, with each tool sent to the worker that owns it (design: `docs/wk19-multi-agent-design.md`).

- **Single agent (built):** calls = tool calls + 1 answer (+ 1 plan when it planned). Measured traces.
- **Supervisor + 3 workers (paper):** documents (search_documents) · data (query_sql, calculate) · outreach (search_web, send_answer_email). Calls = 1 decompose + per active worker (1 plan + its tool calls + 1 return) + 1 synthesise. *Lean* drops the worker's separate plan call.
- **$/call and s/call** are measured on the same rows (single agent), then applied to both designs, as the template asks.

## Supervisor + 3 workers

| Set | n | Single calls/q | Multi calls/q (lean – full) | Multiplier | $/q single | $/q multi (lean – full) | Hand-offs/q | Workers used/q |
|---|---|---|---|---|---|---|---|---|
| KPI-5 (M3) | 20 | 2.05 | 4.05 – 5.05 | **2.0–2.5×** | $0.00044 | $0.00086 – $0.00108 | 3.0 | 1.00 |
| multi-step, plan off (W17) | 6 | 3.17 | 5.50 – 6.83 | **1.7–2.2×** | $0.00067 | $0.00116 – $0.00144 | 3.7 | 1.33 |
| multi-step, plan always (W17) | 6 | 4.50 | 5.83 – 7.17 | **1.3–1.6×** | $0.00082 | $0.00106 – $0.00130 | 3.7 | 1.33 |
| **distinct questions: KPI-5 + multi-step, plan off (26)** | 26 | 2.31 | 4.38 – 5.46 | **1.9–2.4×** | $0.00049 | $0.00093 – $0.00116 | 3.2 | 1.08 |

Complexity: 4 agents · 4 prompts · 6 message paths (dispatch + return per worker) · 3 tool lists (single agent: 1 · 1 · 0 · 1).

## Supervisor + 2 workers

| Set | n | Single calls/q | Multi calls/q (lean – full) | Multiplier | $/q single | $/q multi (lean – full) | Hand-offs/q | Workers used/q |
|---|---|---|---|---|---|---|---|---|
| KPI-5 (M3) | 20 | 2.05 | 4.05 – 5.05 | **2.0–2.5×** | $0.00044 | $0.00086 – $0.00108 | 3.0 | 1.00 |
| multi-step, plan off (W17) | 6 | 3.17 | 5.33 – 6.50 | **1.7–2.1×** | $0.00067 | $0.00112 – $0.00137 | 3.3 | 1.17 |
| multi-step, plan always (W17) | 6 | 4.50 | 5.67 – 6.83 | **1.3–1.5×** | $0.00082 | $0.00103 – $0.00124 | 3.3 | 1.17 |
| **distinct questions: KPI-5 + multi-step, plan off (26)** | 26 | 2.31 | 4.35 – 5.38 | **1.9–2.3×** | $0.00049 | $0.00092 – $0.00114 | 3.1 | 1.04 |

Complexity: 3 agents · 3 prompts · 4 message paths (dispatch + return per worker) · 2 tool lists (single agent: 1 · 1 · 0 · 1).

## Latency proxy (3 workers, lean; distinct questions: KPI-5 + multi-step, plan off)

Measured: 1.90 s per single-agent call (wall time / calls, tool time included).

| | s per question |
|---|---|
| Single agent (measured mean) | 4.4 |
| Multi-agent, workers one after another | 8.4 |
| Multi-agent, workers in parallel (best case) | 8.1 |

Even with the workers in parallel, the supervisor's decompose and synthesise calls sit on the critical path, and these questions rarely need more than one worker.

## Per question (3 workers)

| Set | id | Tools (in order) | Planned | Single | Multi (lean – full) | Workers | Hand-offs |
|---|---|---|---|---|---|---|---|
| KPI-5 (M3) | doc_1 | search_documents | no | 2 | 4 – 5 | documents | 3 |
| KPI-5 (M3) | doc_2 | search_documents | no | 2 | 4 – 5 | documents | 3 |
| KPI-5 (M3) | doc_3 | search_documents | no | 2 | 4 – 5 | documents | 3 |
| KPI-5 (M3) | doc_4 | search_documents | no | 2 | 4 – 5 | documents | 3 |
| KPI-5 (M3) | doc_5 | search_documents | no | 2 | 4 – 5 | documents | 3 |
| KPI-5 (M3) | sql_1 | query_sql | no | 2 | 4 – 5 | data | 3 |
| KPI-5 (M3) | sql_2 | query_sql | no | 2 | 4 – 5 | data | 3 |
| KPI-5 (M3) | sql_3 | query_sql | no | 2 | 4 – 5 | data | 3 |
| KPI-5 (M3) | sql_4 | query_sql | no | 2 | 4 – 5 | data | 3 |
| KPI-5 (M3) | sql_5 | query_sql | no | 2 | 4 – 5 | data | 3 |
| KPI-5 (M3) | calc_1 | calculate | no | 2 | 4 – 5 | data | 3 |
| KPI-5 (M3) | calc_2 | calculate | no | 2 | 4 – 5 | data | 3 |
| KPI-5 (M3) | calc_3 | calculate, calculate | no | 3 | 5 – 6 | data | 3 |
| KPI-5 (M3) | calc_4 | calculate | no | 2 | 4 – 5 | data | 3 |
| KPI-5 (M3) | calc_5 | calculate | no | 2 | 4 – 5 | data | 3 |
| KPI-5 (M3) | web_1 | search_web | no | 2 | 4 – 5 | outreach | 3 |
| KPI-5 (M3) | web_2 | search_web | no | 2 | 4 – 5 | outreach | 3 |
| KPI-5 (M3) | web_3 | search_web | no | 2 | 4 – 5 | outreach | 3 |
| KPI-5 (M3) | web_4 | search_web | no | 2 | 4 – 5 | outreach | 3 |
| KPI-5 (M3) | web_5 | search_web | no | 2 | 4 – 5 | outreach | 3 |
| multi-step, plan off (W17) | ms_1 | query_sql, calculate | no | 3 | 5 – 6 | data | 3 |
| multi-step, plan off (W17) | ms_2 | query_sql, calculate | no | 3 | 5 – 6 | data | 3 |
| multi-step, plan off (W17) | ms_3 | query_sql, query_sql, calculate | no | 4 | 6 – 7 | data | 3 |
| multi-step, plan off (W17) | ms_4 | search_documents, query_sql | no | 3 | 6 – 8 | documents, data | 5 |
| multi-step, plan off (W17) | ms_5 | search_web, search_documents | no | 3 | 6 – 8 | outreach, documents | 5 |
| multi-step, plan off (W17) | ms_6 | query_sql, calculate | no | 3 | 5 – 6 | data | 3 |
| multi-step, plan always (W17) | ms_1 | query_sql, calculate | yes | 4 | 5 – 6 | data | 3 |
| multi-step, plan always (W17) | ms_2 | query_sql, calculate | yes | 4 | 5 – 6 | data | 3 |
| multi-step, plan always (W17) | ms_3 | query_sql, query_sql, calculate | yes | 5 | 6 – 7 | data | 3 |
| multi-step, plan always (W17) | ms_4 | search_documents, query_sql, query_sql | yes | 5 | 7 – 9 | documents, data | 5 |
| multi-step, plan always (W17) | ms_5 | search_web, search_documents | yes | 4 | 6 – 8 | outreach, documents | 5 |
| multi-step, plan always (W17) | ms_6 | query_sql, query_sql, calculate | yes | 5 | 6 – 7 | data | 3 |

Limits: the multi-agent numbers are a model, not a run (the design is paper only, as the lab asks). Worker prompts would be shorter than the single agent's (fewer tools each), and the supervisor's synthesis prompt longer; the same measured $/call is applied to both, per the template.
