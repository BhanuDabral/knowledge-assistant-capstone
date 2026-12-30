# Eval run `nb-1` (golden)

- **eval mode:** `live` · **kb_version:** `capstone_chunks_v2@2026-Q4` · **rows:** 20 · created 2026-12-30 16:16
- **app:** qdrant:capstone_chunks_v2, retrieval dense, k = 3, gpt-4o-mini, cache bypassed
- **neighbours:** 1 chunk(s) before and 2 after each hit
- **RAGAS:** 0.4.4, judge `gpt-4o`, embeddings `text-embedding-3-small` · judge cost ≈ $0.5857 · 258.0 s
- **task-success judge:** W5 judge (rubric v2, gpt-4o) · ≈ $0.0701
- **declined (refusal classifier, gpt-4o-mini):** 2 of 20: g019, g020 · faithfulness and relevance in the gate use answered rows only

## RAG metrics

| Metric | Reads on | All 20 | 18 answerable | judge failures |
|---|---|---|---|---|
| faithfulness | generation | 0.765 | 0.836 | 0 |
| answer_relevance | generation | 0.826 | 0.918 | 0 |
| context_precision | retrieval | 0.733 | 0.815 | 0 |
| context_recall | retrieval | 0.799 | 0.860 | 0 |

## 8-KPI dashboard

| # | KPI | Value |
|---|---|---|
| 1 | Task success rate (judge: accuracy ≥ 3 AND groundedness ≥ 3) | 0.650 |
| 2 | Grounded response rate (faithfulness) | 0.765 |
| 3 | Hallucination rate (1 − faithfulness: unsupported-claim density, a proxy) | 0.235 |
| 4 | Retrieval hit rate (context precision) | 0.733 |
| 5 | Tool success rate | N/A (W13 — no tools yet) |
| 6 | Cost per query (USD) | 0.000189 |
| 7 | Latency p50 / p95 (ms) | 3083 / 3715 |
| 8 | Escalation rate | N/A (W17 — no HITL yet) |

## Extensions

- cache hit rate 0.0 (0 hits) · cache-hit task success — · cache-miss task success 0.650
- 18 answerable entries: task success 0.667
- every row tagged `kb_version=capstone_chunks_v2@2026-Q4` (one KB per run, enforced)

## Lowest faithfulness first

| id | bucket | faithfulness | relevance | precision | recall | task success |
|---|---|---|---|---|---|---|
| g019 | edge | 0.000 | 0.000 | 0.000 | 0.000 | ✓ |
| g020 | edge | 0.250 | 0.000 | 0.000 | 0.500 | ✗ |
| g006 | happy | 0.333 | 0.992 | 0.000 | 0.556 | ✗ |
| g001 | happy | 0.500 | 0.987 | 0.500 | 0.500 | ✓ |
| g005 | happy | 0.500 | 0.987 | 1.000 | 1.000 | ✗ |
| g012 | happy | 0.667 | 0.913 | 1.000 | 1.000 | ✓ |
| g018 | harder | 0.714 | 0.822 | 1.000 | 0.667 | ✓ |
| g013 | happy | 0.800 | 0.922 | 0.333 | 1.000 | ✓ |
