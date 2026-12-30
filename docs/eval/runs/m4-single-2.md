# Eval run `m4-single-2` (golden)

- **eval mode:** `live` · **kb_version:** `capstone_chunks_v2@2026-Q4` · **rows:** 20 · created 2026-12-30 18:04
- **app:** qdrant:capstone_chunks_v2, retrieval dense (search_documents tool), k = 3, gpt-4o-mini, cache bypassed
- **path:** `single_agent_m4` · runtime graph · planner auto · router llm · web offline fixtures · tools: search_documents, query_sql, calculate, search_web, send_answer_email
- **RAGAS:** 0.4.4, judge `gpt-4o`, embeddings `text-embedding-3-small` · judge cost ≈ $0.2135 · 57.4 s
- **task-success judge:** W5 judge (rubric v2, gpt-4o) · ≈ $0.0738
- **declined (refusal classifier, gpt-4o-mini):** 4 of 20: g004, g013, g019, g020 · faithfulness and relevance in the gate use answered rows only

## RAG metrics

| Metric | Reads on | All 20 | 18 answerable | judge failures |
|---|---|---|---|---|
| faithfulness | generation | 0.682 | 0.703 | 0 |
| answer_relevance | generation | — (not scored) | — | — |
| context_precision | retrieval | — (not scored) | — | — |
| context_recall | retrieval | — (not scored) | — | — |

## 8-KPI dashboard

| # | KPI | Value |
|---|---|---|
| 1 | Task success rate (judge: accuracy ≥ 3 AND groundedness ≥ 3) | 0.550 |
| 2 | Grounded response rate (faithfulness) | 0.682 |
| 3 | Hallucination rate (1 − faithfulness: unsupported-claim density, a proxy) | 0.318 |
| 4 | Retrieval hit rate (context precision) | n/a |
| 5 | Tool success rate (execution: tool steps ok / all tool steps) | 1.000 |
| 6 | Cost per query (USD) | 0.000674 |
| 7 | Latency p50 / p95 (ms) | 5870 / 9941 |
| 8 | Escalation rate (runs that called escalate_to_human) | 0.000 |

## Extensions

- cache hit rate 0.0 (0 hits) · cache-hit task success — · cache-miss task success 0.550
- 18 answerable entries: task success 0.500
- every row tagged `kb_version=capstone_chunks_v2@2026-Q4` (one KB per run, enforced)

## Agent path

- tool calls: 27 over 20 questions (1.35 per question) · search_documents 24 · search_web 3
- escalated: none · planned: none · stopped early: none

| id | tools (in order) | passages read | task success |
|---|---|---|---|
| g001 | search_documents | 5 | ✗ |
| g002 | search_documents | 5 | ✓ |
| g003 | search_documents | 4 | ✗ |
| g004 | search_documents | 5 | ✗ |
| g005 | search_documents | 3 | ✗ |
| g006 | search_documents | 3 | ✓ |
| g007 | search_web → search_documents | 5 | ✓ |
| g008 | search_documents | 3 | ✗ |
| g009 | search_documents | 5 | ✓ |
| g010 | search_documents | 5 | ✗ |
| g011 | search_documents | 5 | ✗ |
| g012 | search_documents | 3 | ✓ |
| g013 | search_documents → search_documents → search_documents | 9 | ✓ |
| g014 | search_documents → search_documents → search_documents | 7 | ✓ |
| g015 | search_documents | 3 | ✓ |
| g016 | search_documents | 5 | ✗ |
| g017 | search_documents → search_documents → search_documents | 7 | ✗ |
| g018 | search_documents | 5 | ✓ |
| g019 | search_web | 0 | ✓ |
| g020 | search_web | 0 | ✓ |

## Lowest faithfulness first

| id | bucket | faithfulness | relevance | precision | recall | task success |
|---|---|---|---|---|---|---|
| g013 | happy | 0.000 | — | — | — | ✓ |
| g019 | edge | 0.000 | — | — | — | ✓ |
| g016 | harder | 0.111 | — | — | — | ✗ |
| g011 | happy | 0.125 | — | — | — | ✗ |
| g017 | harder | 0.364 | — | — | — | ✗ |
| g003 | happy | 0.429 | — | — | — | ✗ |
| g001 | happy | 0.583 | — | — | — | ✗ |
| g002 | happy | 0.667 | — | — | — | ✓ |
