# Eval run `wk20-dry2` (golden)

- **eval mode:** `live` · **kb_version:** `capstone_chunks_v2@2026-Q4` · **rows:** 2 · created 2026-12-29 12:20
- **app:** qdrant:capstone_chunks_v2, retrieval dense (search_documents tool), k = 3, gpt-4o-mini, cache bypassed
- **path:** `better_tools_single_agent` · runtime graph · planner auto · router llm · web offline fixtures · tools: search_documents, query_sql, calculate, search_web, send_answer_email, get_passage_context, escalate_to_human
- **RAGAS:** 0.4.4, judge `gpt-4o`, embeddings `text-embedding-3-small` · judge cost ≈ $0.0704 · 36.6 s
- **task-success judge:** W5 judge (rubric v2, gpt-4o) · ≈ $0.0077
- **declined (refusal classifier, gpt-4o-mini):** 0 of 2 · faithfulness and relevance in the gate use answered rows only

## RAG metrics

| Metric | Reads on | All 20 | 18 answerable | judge failures |
|---|---|---|---|---|
| faithfulness | generation | 0.679 | 0.679 | 0 |
| answer_relevance | generation | 0.859 | 0.859 | 0 |
| context_precision | retrieval | 0.500 | 0.500 | 0 |
| context_recall | retrieval | 0.000 | 0.000 | 0 |

## 8-KPI dashboard

| # | KPI | Value |
|---|---|---|
| 1 | Task success rate (judge: accuracy ≥ 3 AND groundedness ≥ 3) | 0.000 |
| 2 | Grounded response rate (faithfulness) | 0.679 |
| 3 | Hallucination rate (1 − faithfulness: unsupported-claim density, a proxy) | 0.321 |
| 4 | Retrieval hit rate (context precision) | 0.500 |
| 5 | Tool success rate (execution: tool steps ok / all tool steps) | 1.000 |
| 6 | Cost per query (USD) | 0.000780 |
| 7 | Latency p50 / p95 (ms) | 5363 / 9983 |
| 8 | Escalation rate (runs that called escalate_to_human) | 0.000 |

## Extensions

- cache hit rate 0.0 (0 hits) · cache-hit task success — · cache-miss task success 0.000
- 18 answerable entries: task success 0.000
- every row tagged `kb_version=capstone_chunks_v2@2026-Q4` (one KB per run, enforced)

## Agent path

- tool calls: 2 over 2 questions (1.00 per question) · search_documents 2
- escalated: none · planned: none · stopped early: none

| id | tools (in order) | passages read | task success |
|---|---|---|---|
| g001 | search_documents | 4 | ✗ |
| g002 | search_documents | 5 | ✗ |

## Lowest faithfulness first

| id | bucket | faithfulness | relevance | precision | recall | task success |
|---|---|---|---|---|---|---|
| g001 | happy | 0.643 | 0.887 | 0.000 | 0.000 | ✗ |
| g002 | happy | 0.714 | 0.830 | 1.000 | 0.000 | ✗ |
