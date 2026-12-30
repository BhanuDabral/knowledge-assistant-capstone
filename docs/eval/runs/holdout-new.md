# Eval run `holdout-new` (holdout_set)

- **eval mode:** `live` · **kb_version:** `capstone_chunks_v2@2026-Q4` · **rows:** 20 · created 2026-12-30 16:22
- **app:** qdrant:capstone_chunks_v2, retrieval dense, k = 3, gpt-4o-mini, cache bypassed
- **neighbours:** 1 chunk(s) before and 2 after each hit
- **task-success judge:** W5 judge (rubric v2, gpt-4o) · ≈ $0.0648
- **declined (refusal classifier, gpt-4o-mini):** 3 of 20: u005, u019, u020 · faithfulness and relevance in the gate use answered rows only

## 8-KPI dashboard

| # | KPI | Value |
|---|---|---|
| 1 | Task success rate (judge: accuracy ≥ 3 AND groundedness ≥ 3) | 0.750 |
| 2 | Grounded response rate (faithfulness) | — (not scored) |
| 3 | Hallucination rate (1 − faithfulness: unsupported-claim density, a proxy) | — (not scored) |
| 4 | Retrieval hit rate (context precision) | — (not scored) |
| 5 | Tool success rate | N/A (W13 — no tools yet) |
| 6 | Cost per query (USD) | 0.000237 |
| 7 | Latency p50 / p95 (ms) | 2861 / 3318 |
| 8 | Escalation rate | N/A (W17 — no HITL yet) |

## Extensions

- cache hit rate 0.0 (0 hits) · cache-hit task success — · cache-miss task success 0.750
- 18 answerable entries: task success 0.722
- every row tagged `kb_version=capstone_chunks_v2@2026-Q4` (one KB per run, enforced)

## Per row

| id | cache hit | task success | accuracy | groundedness |
|---|---|---|---|---|
| u001 | miss | ✓ | 4 | 4 |
| u002 | miss | ✓ | 4 | 4 |
| u003 | miss | ✓ | 4 | 4 |
| u004 | miss | ✓ | 4 | 4 |
| u005 | miss | ✗ | 1 | 4 |
| u006 | miss | ✗ | 1 | 1 |
| u007 | miss | ✓ | 3 | 3 |
| u008 | miss | ✓ | 3 | 4 |
| u009 | miss | ✓ | 4 | 4 |
| u010 | miss | ✓ | 4 | 4 |
| u011 | miss | ✓ | 4 | 4 |
| u012 | miss | ✓ | 4 | 4 |
| u013 | miss | ✓ | 4 | 4 |
| u014 | miss | ✗ | 2 | 2 |
| u015 | miss | ✓ | 3 | 3 |
| u016 | miss | ✗ | 1 | 1 |
| u017 | miss | ✓ | 3 | 3 |
| u018 | miss | ✗ | 2 | 2 |
| u019 | miss | ✓ | 4 | 4 |
| u020 | miss | ✓ | 4 | 4 |
