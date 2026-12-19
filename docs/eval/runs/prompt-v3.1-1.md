# Eval run `prompt-v3.1-1` (golden)

- **eval mode:** `live` · **kb_version:** `capstone_chunks_v2@2026-Q4` · **rows:** 20 · created 2026-12-19 21:27
- **app:** qdrant:capstone_chunks_v2, retrieval dense, k = 3, gpt-4o-mini, cache bypassed
- **RAGAS:** 0.4.4, judge `gpt-4o`, embeddings `text-embedding-3-small` · judge cost ≈ $0.4974 · 257.4 s
- **task-success judge:** W5 judge (rubric v2, gpt-4o) · ≈ $0.069
- **declined (refusal classifier, gpt-4o-mini):** 7 of 20: g001, g006, g011, g017, g018, g019, g020 · faithfulness and relevance in the gate use answered rows only

## RAG metrics

| Metric | Reads on | All 20 | 18 answerable | judge failures |
|---|---|---|---|---|
| faithfulness | generation | 0.664 | 0.691 | 0 |
| answer_relevance | generation | 0.599 | 0.665 | 0 |
| context_precision | retrieval | 0.375 | 0.417 | 0 |
| context_recall | retrieval | 0.436 | 0.457 | 0 |

## 8-KPI dashboard

| # | KPI | Value |
|---|---|---|
| 1 | Task success rate (judge: accuracy ≥ 3 AND groundedness ≥ 3) | 0.400 |
| 2 | Grounded response rate (faithfulness) | 0.664 |
| 3 | Hallucination rate (1 − faithfulness: unsupported-claim density, a proxy) | 0.336 |
| 4 | Retrieval hit rate (context precision) | 0.375 |
| 5 | Tool success rate | N/A (W13 — no tools yet) |
| 6 | Cost per query (USD) | 0.000177 |
| 7 | Latency p50 / p95 (ms) | 2436 / 3591 |
| 8 | Escalation rate | N/A (W17 — no HITL yet) |

## Extensions

- cache hit rate 0.0 (0 hits) · cache-hit task success — · cache-miss task success 0.400
- 18 answerable entries: task success 0.333
- every row tagged `kb_version=capstone_chunks_v2@2026-Q4` (one KB per run, enforced)

## Lowest faithfulness first

| id | bucket | faithfulness | relevance | precision | recall | task success |
|---|---|---|---|---|---|---|
| g017 | harder | 0.000 | 0.000 | 0.000 | 0.000 | ✗ |
| g018 | harder | 0.000 | 0.000 | 0.000 | 0.333 | ✗ |
| g016 | harder | 0.200 | 0.969 | 0.000 | 0.000 | ✗ |
| g001 | happy | 0.333 | 0.000 | 0.000 | 0.000 | ✗ |
| g019 | edge | 0.333 | 0.000 | 0.000 | 0.000 | ✓ |
| g011 | happy | 0.500 | 0.000 | 0.000 | 0.000 | ✗ |
| g020 | edge | 0.500 | 0.000 | 0.000 | 0.500 | ✓ |
| g004 | happy | 0.667 | 0.986 | 0.000 | 0.500 | ✗ |
