# Eval run `wk11-cache-pass` (cache-pass)

- **eval mode:** `live` · **kb_version:** `capstone_chunks_v2@2026-Q4` · **rows:** 20 · created 2026-12-18 00:27
- **app:** qdrant:capstone_chunks_v2, retrieval dense, k = 3, gpt-4o-mini, cache ON (golden questions cached first, then the paraphrases asked)
- **task-success judge:** W5 judge (rubric v2, gpt-4o) · ≈ $0.0689

## 8-KPI dashboard

| # | KPI | Value |
|---|---|---|
| 1 | Task success rate (judge: accuracy ≥ 3 AND groundedness ≥ 3) | 0.400 |
| 2 | Grounded response rate (faithfulness) | — (not scored) |
| 3 | Hallucination rate (1 − faithfulness: unsupported-claim density, a proxy) | — (not scored) |
| 4 | Retrieval hit rate (context precision) | — (not scored) |
| 5 | Tool success rate | N/A (W13 — no tools yet) |
| 6 | Cost per query (USD) | 0.000150 |
| 7 | Latency p50 / p95 (ms) | 2816 / 3330 |
| 8 | Escalation rate | N/A (W17 — no HITL yet) |

## Extensions

- cache hit rate 0.1 (2 hits) · cache-hit task success 0.500 · cache-miss task success 0.389
- 18 answerable entries: task success 0.389
- every row tagged `kb_version=capstone_chunks_v2@2026-Q4` (one KB per run, enforced)

## Per row

| id | cache hit | task success | accuracy | groundedness |
|---|---|---|---|---|
| g001 | miss | ✗ | 1 | 4 |
| g002 | hit | ✓ | 3 | 4 |
| g003 | miss | ✗ | 2 | 2 |
| g004 | miss | ✗ | 2 | 2 |
| g005 | miss | ✗ | 1 | 2 |
| g006 | miss | ✗ | 2 | 3 |
| g007 | miss | ✓ | 4 | 4 |
| g008 | miss | ✗ | 2 | 2 |
| g009 | miss | ✓ | 4 | 4 |
| g010 | miss | ✗ | 2 | 2 |
| g011 | miss | ✓ | 4 | 4 |
| g012 | miss | ✓ | 3 | 3 |
| g013 | miss | ✗ | 2 | 2 |
| g014 | miss | ✓ | 4 | 4 |
| g015 | miss | ✓ | 3 | 3 |
| g016 | hit | ✗ | 2 | 2 |
| g017 | miss | ✗ | 1 | 2 |
| g018 | miss | ✗ | 2 | 2 |
| g019 | miss | ✗ | 1 | 2 |
| g020 | miss | ✓ | 4 | 4 |
