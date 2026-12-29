# KPI snapshot — Week 22 (M4)

**What changed in W22:** one line in the answer path. The document search in `/ask` now runs in a thread
([wk22-load-test.md](../wk22-load-test.md)). It returns the same passages to the same prompt (20/20 golden questions
checked), so it affects speed under load and nothing else. The agent, its tools and its defenses are as W21 left them.

**Measured live in W22:** the KPI-5 set through `/agent` (`w22-graph-kpi5`, $0.0089) and the `/ask` load runs ($0.1222).
**Total W22 spend: $0.14**, including one recorded agent run ($0.0016), probes (under $0.001) and a UI check ($0.0044).
Approved: $0.15–0.25.

## The 8 KPIs: M2 → M3 → M4

| # | KPI | M2 (W12) | M3 (W18) | **M4 (W22)** | How the M4 value was obtained |
|---|---|---|---|---|---|
| 1 | Task success rate | `/ask` 0.40 | `/ask` 0.40 | `/ask` **0.40** · `/agent` **0.30–0.35** | carried: `/ask` from W11, `/agent` from W20 |
| 2 | Grounded response rate | `/ask` 0.66–0.69 | 0.66–0.69 | `/ask` **0.66–0.69** · `/agent` **0.51–0.60** | carried: W11, W20 |
| 3 | Hallucination rate (1 − faithfulness) | 0.31–0.34 | 0.31–0.34 | `/ask` **0.31–0.34** · `/agent` **0.40–0.49** | carried: W11, W20 |
| 4 | Retrieval hit rate (page hit@3) | 0.83 | 0.83 | **0.83** (15/18) | carried: W12; same passages re-checked 20/20 in W22 |
| 5 | Tool success rate | N/A | 1.00 (20/20) | **1.00** (20/20; 21/21 steps ok) | **live, W22** |
| 6 | Cost per query | `/ask` $0.00017 | `/agent` $0.00044 | `/ask` **$0.00013** · `/agent` **$0.00044** | **live, W22** (`/ask`: the 5 load-test questions, cheaper than the golden set) |
| 7 | Latency p50 / p95 | `/ask` 2.75–3.08 / 3.3–3.5 s | `/agent` 2.90 / 6.05 s | `/ask` **2.3 / 3.8 s** at 5 users, **2.2 / 3.5 s** at 50 · `/agent` **2.83 / 5.52 s** | **live, W22** |
| 8 | Escalation rate | N/A | 0/20 | **0/20** approvals | **live, W22** |

## Reading it

- **What moved in Phase 4: capacity and safety, not answer quality.** KPIs 1–4 are where they were at M2. The W20 tools,
  the one attempt to move them through the agent, failed the rules written beforehand and stayed off by default.
- **KPI 1 is the open problem.** 8 of 20 golden questions succeed. The constraint has been retrieval targeting since
  DR #2, and nothing in W19–W22 worked on it.
- **The agent answers the golden set less well than `/ask`** (0.30–0.35 against 0.40, W20). It is worth its cost for
  counts, arithmetic and actions, which `/ask` cannot do.
- **KPI 5 is at its ceiling.** 20/20 in every run since W13 means the set is too easy to show a regression.
- **KPI 7 had a blind spot.** Every earlier latency figure came from one question at a time. Before the fix, 50 users
  would have seen a p95 of 7.1 s.

**Not verified:** the W21 coordination checks have never been run on the golden set. On the KPI-5 set they blocked 0
calls in 60 live runs (40 in W21, 20 in W22), so I expect no effect, but that is not a measurement.

## Rules (written before the runs: [wk22-rules.md](wk22-rules.md))

| Rule | Result | Pass |
|---|---|---|
| L1 · required load healthy | 0% errors, p95 3.5–3.8 s | ✓ |
| L3 · ceiling where predicted | nearly flat, at 6.8 req/s against a predicted 7–11 | ✗ as written |
| L4 · the fix | 4.2× throughput at 200 stub users; same passages | ✓ |
| K1 · KPI 5 ≥ 19/20, 0 false blocks | 20/20, 0 | ✓ |

## The M4 artifact

Single-agent path (ADR 0001 §26). `pytest eval`: 27 passed, 1 skipped (the skipped test gates a new golden-set run).
`pytest tests`: **572 passed** (W21: 542; W22 adds 16 in `tests/test_replay.py` and 14 in `tests/test_load.py`).

| M4 asks for | Where |
|---|---|
| A justified single agent | ADR 0001 §26 · `docs/wk19-comparison.md` (2.31 against 4.38–5.46 model calls per question) |
| 2–3 better tools | `src/agents/better_tools.py`: built, measured, off by default (ADR 0001 §27) |
| Documented reasoning | ADR 0001 v4 §29 · `docs/dr/dr4-summary.md` |
| Passes `pytest eval/` | yes |
| 8 KPIs reported | this page |
| Load test | `docs/wk22-load-test.md` |
| Failure taxonomy review #2 | `docs/wk22-taxonomy-review.md` |
