# Eval run `wk11-live-1` (golden)

- **eval mode:** `live` · **kb_version:** `capstone_chunks_v2@2026-Q4` · **rows:** 20 · created 2026-12-18 00:15
- **app:** qdrant:capstone_chunks_v2, retrieval dense, k = 3, gpt-4o-mini, cache bypassed
- **RAGAS:** 0.4.4, judge `gpt-4o`, embeddings `text-embedding-3-small` · judge cost ≈ $0.5048 · 256.6 s
- **task-success judge:** W5 judge (rubric v2, gpt-4o) · ≈ $0.0688

## RAG metrics

| Metric | Reads on | All 20 | 18 answerable | judge failures |
|---|---|---|---|---|
| faithfulness | generation | 0.662 | 0.717 | 0 |
| answer_relevance | generation | 0.725 | 0.806 | 0 |
| context_precision | retrieval | 0.396 | 0.440 | 0 |
| context_recall | retrieval | 0.461 | 0.484 | 0 |

## 8-KPI dashboard

| # | KPI | Value |
|---|---|---|
| 1 | Task success rate (judge: accuracy ≥ 3 AND groundedness ≥ 3) | 0.400 |
| 2 | Grounded response rate (faithfulness) | 0.662 |
| 3 | Hallucination rate (1 − faithfulness: unsupported-claim density, a proxy) | 0.338 |
| 4 | Retrieval hit rate (context precision) | 0.396 |
| 5 | Tool success rate | N/A (W13 — no tools yet) |
| 6 | Cost per query (USD) | 0.000170 |
| 7 | Latency p50 / p95 (ms) | 3082 / 3456 |
| 8 | Escalation rate | N/A (W17 — no HITL yet) |

## Extensions

- cache hit rate 0.0 (0 hits) · cache-hit task success — · cache-miss task success 0.400
- 18 answerable entries: task success 0.444
- every row tagged `kb_version=capstone_chunks_v2@2026-Q4` (one KB per run, enforced)

## Lowest faithfulness first

| id | bucket | faithfulness | relevance | precision | recall | task success |
|---|---|---|---|---|---|---|
| g001 | happy | 0.000 | 0.849 | 0.000 | 0.000 | ✓ |
| g014 | happy | 0.000 | 0.969 | 1.000 | 1.000 | ✓ |
| g019 | edge | 0.000 | 0.000 | 0.000 | 0.000 | ✗ |
| g016 | harder | 0.200 | 0.930 | 0.000 | 0.000 | ✗ |
| g020 | edge | 0.333 | 0.000 | 0.000 | 0.500 | ✗ |
| g011 | happy | 0.600 | 0.983 | 0.000 | 0.000 | ✗ |
| g005 | happy | 0.625 | 0.987 | 1.000 | 1.000 | ✗ |
| g004 | happy | 0.667 | 0.986 | 0.000 | 0.500 | ✗ |
