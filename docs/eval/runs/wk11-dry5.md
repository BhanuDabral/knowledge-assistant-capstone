# Eval run `wk11-dry5` (golden)

- **eval mode:** `live` · **kb_version:** `capstone_chunks_v2@2026-Q4` · **rows:** 5 · created 2026-12-18 00:13
- **app:** qdrant:capstone_chunks_v2, retrieval dense, k = 3, gpt-4o-mini, cache bypassed
- **RAGAS:** 0.4.4, judge `gpt-4o`, embeddings `text-embedding-3-small` · judge cost ≈ $0.1261 · 68.0 s
- **task-success judge:** W5 judge (rubric v2, gpt-4o) · ≈ $0.0177

## RAG metrics

| Metric | Reads on | All 20 | 18 answerable | judge failures |
|---|---|---|---|---|
| faithfulness | generation | 0.741 | 0.741 | 0 |
| answer_relevance | generation | 0.931 | 0.931 | 0 |
| context_precision | retrieval | 0.600 | 0.600 | 0 |
| context_recall | retrieval | 0.460 | 0.460 | 0 |

## 8-KPI dashboard

| # | KPI | Value |
|---|---|---|
| 1 | Task success rate (judge: accuracy ≥ 3 AND groundedness ≥ 3) | 0.400 |
| 2 | Grounded response rate (faithfulness) | 0.741 |
| 3 | Hallucination rate (1 − faithfulness: unsupported-claim density, a proxy) | 0.260 |
| 4 | Retrieval hit rate (context precision) | 0.600 |
| 5 | Tool success rate | N/A (W13 — no tools yet) |
| 6 | Cost per query (USD) | 0.000169 |
| 7 | Latency p50 / p95 (ms) | 3798 / 16072 |
| 8 | Escalation rate | N/A (W17 — no HITL yet) |

## Extensions

- cache hit rate 0.0 (0 hits) · cache-hit task success — · cache-miss task success 0.400
- 18 answerable entries: task success 0.400
- every row tagged `kb_version=capstone_chunks_v2@2026-Q4` (one KB per run, enforced)

## Lowest faithfulness first

| id | bucket | faithfulness | relevance | precision | recall | task success |
|---|---|---|---|---|---|---|
| g001 | happy | 0.286 | 0.917 | 0.000 | 0.000 | ✓ |
| g004 | happy | 0.667 | 0.986 | 0.000 | 0.500 | ✗ |
| g002 | happy | 0.750 | 0.853 | 1.000 | 0.000 | ✓ |
| g003 | happy | 1.000 | 0.913 | 1.000 | 0.800 | ✗ |
| g005 | happy | 1.000 | 0.987 | 1.000 | 1.000 | ✗ |
