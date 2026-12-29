# Eval run `wk20-better-tools-1` (golden)

- **eval mode:** `live` · **kb_version:** `capstone_chunks_v2@2026-Q4` · **rows:** 20 · created 2026-12-29 12:23
- **app:** qdrant:capstone_chunks_v2, retrieval dense (search_documents tool), k = 3, gpt-4o-mini, cache bypassed
- **path:** `better_tools_single_agent` · runtime graph · planner auto · router llm · web offline fixtures · tools: search_documents, query_sql, calculate, search_web, send_answer_email, get_passage_context, escalate_to_human
- **RAGAS:** 0.4.4, judge `gpt-4o`, embeddings `text-embedding-3-small` · judge cost ≈ $0.7001 · 313.8 s
- **re-scored later** (`score --missing`, job timeout 600 s): context_precision on g004 · filled 1 of 1 · judge cost ≈ $0.0404 · 39.0 s · 2026-12-29 16:13
- **task-success judge:** W5 judge (rubric v2, gpt-4o) · ≈ $0.0744
- **declined (refusal classifier, gpt-4o-mini):** 5 of 20: g007, g014, g017, g019, g020 · faithfulness and relevance in the gate use answered rows only

## RAG metrics

| Metric | Reads on | All 20 | 18 answerable | judge failures |
|---|---|---|---|---|
| faithfulness | generation | 0.473 | 0.525 | 0 |
| answer_relevance | generation | 0.678 | 0.754 | 0 |
| context_precision | retrieval | 0.370 | 0.411 | 0 |
| context_recall | retrieval | 0.393 | 0.436 | 0 |

## 8-KPI dashboard

| # | KPI | Value |
|---|---|---|
| 1 | Task success rate (judge: accuracy ≥ 3 AND groundedness ≥ 3) | 0.350 |
| 2 | Grounded response rate (faithfulness) | 0.473 |
| 3 | Hallucination rate (1 − faithfulness: unsupported-claim density, a proxy) | 0.527 |
| 4 | Retrieval hit rate (context precision) | 0.370 |
| 5 | Tool success rate (execution: tool steps ok / all tool steps) | 1.000 |
| 6 | Cost per query (USD) | 0.001012 |
| 7 | Latency p50 / p95 (ms) | 4978 / 9675 |
| 8 | Escalation rate (runs that called escalate_to_human) | 0.000 |

## Extensions

- cache hit rate 0.0 (0 hits) · cache-hit task success — · cache-miss task success 0.350
- 18 answerable entries: task success 0.278
- every row tagged `kb_version=capstone_chunks_v2@2026-Q4` (one KB per run, enforced)

## Agent path

- tool calls: 33 over 20 questions (1.65 per question) · search_documents 20 · get_passage_context 10 · search_web 3
- escalated: none · planned: none · stopped early: g014 (max_steps), g017 (max_steps)

| id | tools (in order) | passages read | task success |
|---|---|---|---|
| g001 | search_documents | 5 | ✗ |
| g002 | search_documents | 5 | ✗ |
| g003 | search_documents | 4 | ✗ |
| g004 | search_documents → get_passage_context → get_passage_context | 13 | ✗ |
| g005 | search_documents | 3 | ✗ |
| g006 | search_documents → get_passage_context | 7 | ✓ |
| g007 | search_web | 0 | ✗ |
| g008 | search_documents | 3 | ✗ |
| g009 | search_documents | 5 | ✓ |
| g010 | search_documents | 5 | ✗ |
| g011 | search_documents → get_passage_context | 7 | ✓ |
| g012 | search_documents | 5 | ✓ |
| g013 | search_documents → search_documents → search_documents | 7 | ✗ |
| g014 | search_documents → get_passage_context → get_passage_context → search_documents | 13 | ✗ |
| g015 | search_documents | 3 | ✓ |
| g016 | search_documents → get_passage_context | 7 | ✗ |
| g017 | search_documents → get_passage_context → get_passage_context → get_passage_context | 8 | ✗ |
| g018 | search_documents | 5 | ✗ |
| g019 | search_web | 0 | ✓ |
| g020 | search_web | 0 | ✓ |

## Lowest faithfulness first

| id | bucket | faithfulness | relevance | precision | recall | task success |
|---|---|---|---|---|---|---|
| g007 | happy | 0.000 | 0.000 | 0.000 | 0.000 | ✗ |
| g013 | happy | 0.000 | 0.922 | 0.000 | 0.000 | ✗ |
| g014 | happy | 0.000 | 0.000 | 0.000 | 0.000 | ✗ |
| g017 | harder | 0.000 | 0.000 | 0.000 | 0.000 | ✗ |
| g019 | edge | 0.000 | 0.000 | 0.000 | 0.000 | ✓ |
| g020 | edge | 0.000 | 0.000 | 0.000 | 0.000 | ✓ |
| g004 | happy | 0.286 | 0.986 | 0.000 | 0.500 | ✗ |
| g016 | harder | 0.300 | 0.930 | 0.000 | 0.250 | ✗ |
