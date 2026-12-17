# Eval run `offline-proxy` (golden)

> ⚠️ **MODE: offline-proxy.** Deterministic token-overlap proxies on synthetic rows, for CI. **Not RAGAS numbers**: never put these in the snapshot.

- **eval mode:** `offline-proxy` · **kb_version:** `offline-synthetic` · **rows:** 20 · created 2026-12-18 00:10

## RAG metrics

| Metric | Reads on | All 20 | 18 answerable | judge failures |
|---|---|---|---|---|
| faithfulness | generation | 0.889 | 0.928 | 0 |
| answer_relevance | generation | 0.709 | 0.702 | 0 |
| context_precision | retrieval | 0.650 | 0.648 | 0 |
| context_recall | retrieval | 0.936 | 0.928 | 0 |

## 8-KPI dashboard

| # | KPI | Value |
|---|---|---|
| 1 | Task success rate (offline rule: faithfulness ≥ 0.65 AND relevance ≥ 0.40) | 0.850 |
| 2 | Grounded response rate (faithfulness) | 0.889 |
| 3 | Hallucination rate (1 − faithfulness: unsupported-claim density, a proxy) | 0.111 |
| 4 | Retrieval hit rate (context precision) | 0.650 |
| 5 | Tool success rate | N/A (W13 — no tools yet) |
| 6 | Cost per query (USD) | 0.000171 |
| 7 | Latency p50 / p95 (ms) | 184 / 785 |
| 8 | Escalation rate | N/A (W17 — no HITL yet) |

## Extensions

- cache hit rate 0.65 (13 hits) · cache-hit task success 0.923 · cache-miss task success 0.714
- 18 answerable entries: task success 0.889
- every row tagged `kb_version=offline-synthetic` (one KB per run, enforced)

## Lowest faithfulness first

| id | bucket | faithfulness | relevance | precision | recall | task success |
|---|---|---|---|---|---|---|
| g019 | edge | 0.059 | 0.857 | 0.667 | 1.000 | ✗ |
| g005 | happy | 0.239 | 0.667 | 0.500 | 0.239 | ✗ |
| g015 | harder | 0.474 | 0.708 | 0.500 | 0.474 | ✗ |
| g001 | happy | 1.000 | 0.731 | 0.667 | 1.000 | ✓ |
| g002 | happy | 1.000 | 0.643 | 0.667 | 1.000 | ✓ |
| g003 | happy | 1.000 | 0.643 | 0.667 | 1.000 | ✓ |
| g004 | happy | 1.000 | 0.714 | 0.667 | 1.000 | ✓ |
| g006 | happy | 1.000 | 0.611 | 0.667 | 1.000 | ✓ |
