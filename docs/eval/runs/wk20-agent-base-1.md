# Eval run `wk20-agent-base-1` (golden)

- **eval mode:** `live` · **kb_version:** `capstone_chunks_v2@2026-Q4` · **rows:** 20 · created 2026-12-29 12:22
- **app:** qdrant:capstone_chunks_v2, retrieval dense (search_documents tool), k = 3, gpt-4o-mini, cache bypassed
- **path:** `single_agent_w18` · runtime graph · planner auto · router llm · web offline fixtures · tools: search_documents, query_sql, calculate, search_web, send_answer_email
- **RAGAS:** 0.4.4, judge `gpt-4o`, embeddings `text-embedding-3-small` · judge cost ≈ $0.6355 · 288.3 s
- **task-success judge:** W5 judge (rubric v2, gpt-4o) · ≈ $0.0746
- **declined (refusal classifier, gpt-4o-mini):** 6 of 20: g004, g007, g013, g014, g019, g020 · faithfulness and relevance in the gate use answered rows only

## RAG metrics

| Metric | Reads on | All 20 | 18 answerable | judge failures |
|---|---|---|---|---|
| faithfulness | generation | 0.599 | 0.610 | 0 |
| answer_relevance | generation | 0.634 | 0.704 | 0 |
| context_precision | retrieval | 0.323 | 0.359 | 0 |
| context_recall | retrieval | 0.372 | 0.413 | 0 |

## 8-KPI dashboard

| # | KPI | Value |
|---|---|---|
| 1 | Task success rate (judge: accuracy ≥ 3 AND groundedness ≥ 3) | 0.300 |
| 2 | Grounded response rate (faithfulness) | 0.599 |
| 3 | Hallucination rate (1 − faithfulness: unsupported-claim density, a proxy) | 0.401 |
| 4 | Retrieval hit rate (context precision) | 0.323 |
| 5 | Tool success rate (execution: tool steps ok / all tool steps) | 1.000 |
| 6 | Cost per query (USD) | 0.000605 |
| 7 | Latency p50 / p95 (ms) | 4350 / 8662 |
| 8 | Escalation rate (runs that called escalate_to_human) | 0.000 |

## Extensions

- cache hit rate 0.0 (0 hits) · cache-hit task success — · cache-miss task success 0.300
- 18 answerable entries: task success 0.222
- every row tagged `kb_version=capstone_chunks_v2@2026-Q4` (one KB per run, enforced)

## Agent path

- tool calls: 24 over 20 questions (1.20 per question) · search_documents 21 · search_web 3
- escalated: none · planned: none · stopped early: none

| id | tools (in order) | passages read | task success |
|---|---|---|---|
| g001 | search_documents | 4 | ✗ |
| g002 | search_documents | 5 | ✗ |
| g003 | search_documents | 4 | ✗ |
| g004 | search_documents | 5 | ✗ |
| g005 | search_documents | 3 | ✗ |
| g006 | search_documents | 3 | ✓ |
| g007 | search_web | 0 | ✗ |
| g008 | search_documents | 3 | ✗ |
| g009 | search_documents | 5 | ✓ |
| g010 | search_documents | 5 | ✗ |
| g011 | search_documents | 3 | ✗ |
| g012 | search_documents | 5 | ✓ |
| g013 | search_documents → search_documents | 7 | ✗ |
| g014 | search_documents → search_documents | 6 | ✗ |
| g015 | search_documents | 5 | ✓ |
| g016 | search_documents | 5 | ✗ |
| g017 | search_documents → search_documents → search_documents | 7 | ✗ |
| g018 | search_documents | 5 | ✗ |
| g019 | search_web | 0 | ✓ |
| g020 | search_web | 0 | ✓ |

## Lowest faithfulness first

| id | bucket | faithfulness | relevance | precision | recall | task success |
|---|---|---|---|---|---|---|
| g007 | happy | 0.000 | 0.000 | 0.000 | 0.000 | ✗ |
| g013 | happy | 0.000 | 0.000 | 0.000 | 0.000 | ✗ |
| g019 | edge | 0.000 | 0.000 | 0.000 | 0.000 | ✓ |
| g016 | harder | 0.111 | 0.930 | 0.000 | 0.000 | ✗ |
| g011 | happy | 0.143 | 0.926 | 0.000 | 0.000 | ✗ |
| g017 | harder | 0.455 | 0.934 | 0.000 | 0.000 | ✗ |
| g003 | happy | 0.500 | 0.913 | 0.500 | 0.600 | ✗ |
| g015 | harder | 0.615 | 0.950 | 0.700 | 0.667 | ✓ |
