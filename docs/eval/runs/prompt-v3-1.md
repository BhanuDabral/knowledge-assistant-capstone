# Eval run `prompt-v3-1` (golden)

- **eval mode:** `live` · **kb_version:** `capstone_chunks_v2@2026-Q4` · **rows:** 20 · created 2026-12-19 21:03
- **app:** qdrant:capstone_chunks_v2, retrieval dense, k = 3, gpt-4o-mini, cache bypassed
- **RAGAS:** 0.4.4, judge `gpt-4o`, embeddings `text-embedding-3-small` · judge cost ≈ $0.4959 · 255.6 s
- **task-success judge:** W5 judge (rubric v2, gpt-4o) · ≈ $0.0682

## RAG metrics

| Metric | Reads on | All 20 | 18 answerable | judge failures |
|---|---|---|---|---|
| faithfulness | generation | 0.733 | 0.759 | 0 |
| answer_relevance | generation | 0.655 | 0.727 | 0 |
| context_precision | retrieval | 0.425 | 0.472 | 0 |
| context_recall | retrieval | 0.436 | 0.457 | 0 |

## 8-KPI dashboard

| # | KPI | Value |
|---|---|---|
| 1 | Task success rate (judge: accuracy ≥ 3 AND groundedness ≥ 3) | 0.450 |
| 2 | Grounded response rate (faithfulness) | 0.733 |
| 3 | Hallucination rate (1 − faithfulness: unsupported-claim density, a proxy) | 0.267 |
| 4 | Retrieval hit rate (context precision) | 0.425 |
| 5 | Tool success rate | N/A (W13 — no tools yet) |
| 6 | Cost per query (USD) | 0.000185 |
| 7 | Latency p50 / p95 (ms) | 3088 / 4891 |
| 8 | Escalation rate | N/A (W17 — no HITL yet) |

## Extensions

- cache hit rate 0.0 (0 hits) · cache-hit task success — · cache-miss task success 0.450
- 18 answerable entries: task success 0.389
- every row tagged `kb_version=capstone_chunks_v2@2026-Q4` (one KB per run, enforced)

## Lowest faithfulness first

| id | bucket | faithfulness | relevance | precision | recall | task success |
|---|---|---|---|---|---|---|
| g019 | edge | 0.000 | 0.000 | 0.000 | 0.000 | ✓ |
| g016 | harder | 0.143 | 0.738 | 0.000 | 0.000 | ✗ |
| g001 | happy | 0.167 | 0.793 | 0.000 | 0.000 | ✓ |
| g005 | happy | 0.333 | 0.987 | 0.583 | 1.000 | ✗ |
| g002 | happy | 0.500 | 0.880 | 1.000 | 0.000 | ✗ |
| g004 | happy | 0.500 | 0.986 | 0.000 | 0.500 | ✗ |
| g011 | happy | 0.500 | 0.000 | 0.000 | 0.000 | ✗ |
| g009 | happy | 0.800 | 0.911 | 0.583 | 1.000 | ✓ |
