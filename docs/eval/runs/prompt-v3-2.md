# Eval run `prompt-v3-2` (golden)

- **eval mode:** `live` · **kb_version:** `capstone_chunks_v2@2026-Q4` · **rows:** 20 · created 2026-12-19 21:09
- **app:** qdrant:capstone_chunks_v2, retrieval dense, k = 3, gpt-4o-mini, cache bypassed
- **RAGAS:** 0.4.4, judge `gpt-4o`, embeddings `text-embedding-3-small` · judge cost ≈ $0.4958 · 255.5 s
- **task-success judge:** W5 judge (rubric v2, gpt-4o) · ≈ $0.0686

## RAG metrics

| Metric | Reads on | All 20 | 18 answerable | judge failures |
|---|---|---|---|---|
| faithfulness | generation | 0.738 | 0.819 | 0 |
| answer_relevance | generation | 0.807 | 0.896 | 0 |
| context_precision | retrieval | 0.375 | 0.417 | 0 |
| context_recall | retrieval | 0.461 | 0.484 | 0 |

## 8-KPI dashboard

| # | KPI | Value |
|---|---|---|
| 1 | Task success rate (judge: accuracy ≥ 3 AND groundedness ≥ 3) | 0.500 |
| 2 | Grounded response rate (faithfulness) | 0.738 |
| 3 | Hallucination rate (1 − faithfulness: unsupported-claim density, a proxy) | 0.263 |
| 4 | Retrieval hit rate (context precision) | 0.375 |
| 5 | Tool success rate | N/A (W13 — no tools yet) |
| 6 | Cost per query (USD) | 0.000185 |
| 7 | Latency p50 / p95 (ms) | 2597 / 3408 |
| 8 | Escalation rate | N/A (W17 — no HITL yet) |

## Extensions

- cache hit rate 0.0 (0 hits) · cache-hit task success — · cache-miss task success 0.500
- 18 answerable entries: task success 0.444
- every row tagged `kb_version=capstone_chunks_v2@2026-Q4` (one KB per run, enforced)

## Lowest faithfulness first

| id | bucket | faithfulness | relevance | precision | recall | task success |
|---|---|---|---|---|---|---|
| g014 | happy | 0.000 | 0.977 | 1.000 | 1.000 | ✓ |
| g019 | edge | 0.000 | 0.000 | 0.000 | 0.000 | ✓ |
| g020 | edge | 0.000 | 0.000 | 0.000 | 0.500 | ✓ |
| g016 | harder | 0.143 | 0.746 | 0.000 | 0.000 | ✗ |
| g001 | happy | 0.500 | 0.987 | 0.000 | 0.000 | ✓ |
| g011 | happy | 0.500 | 0.641 | 0.000 | 0.000 | ✗ |
| g018 | harder | 0.750 | 0.811 | 0.000 | 0.333 | ✗ |
| g006 | happy | 0.857 | 0.992 | 0.000 | 0.000 | ✗ |
