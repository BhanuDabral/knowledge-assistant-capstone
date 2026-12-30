# KPI snapshot — Week 22 (M4)

**Chosen architecture: a single agent** ([ADR 0005](../adr/0005-multi-agent-decision.md)). The app has two paths: `/ask`, the fixed RAG path for
document questions, and `/agent`, one LangGraph agent with five tools. The alternative is a supervisor with two workers, built and run on
30/12/2026 ([report](../experiments/m4-multi-agent.md)).

**What changed in the system since M3:** the search in `/ask` runs in a thread (W22), and `/ask` joins each passage with its neighbours
(30/12, after DR #4). The agent gained coordination checks (W21); its tools are the same.

## The 8 KPIs: M2 → M3 → M4

| # | KPI | M2 (W12) | M3 (W18) | **M4 (W22)** | How the M4 value was obtained |
|---|---|---|---|---|---|
| 1 | Task success rate | `/ask` 0.40 | `/ask` 0.40 | `/ask` **0.65** · `/agent` **0.30–0.50** | live, 30/12, two runs each |
| 2 | Grounded response rate | `/ask` 0.66–0.69 | `/ask` 0.66–0.69 | `/ask` **0.77–0.78** · `/agent` **0.57–0.68** | live, 30/12 |
| 3 | Hallucination rate (1 − faithfulness) | `/ask` 0.31–0.34 | `/ask` 0.31–0.34 | `/ask` **0.22–0.23** · `/agent` **0.32–0.43** | live, 30/12 |
| 4 | Retrieval hit rate (right page) | `/ask` 0.83 | `/ask` 0.83 | `/ask` **0.83** (15/18) · `/agent` **0.72–0.78** | `/ask`: same passages as W12, checked 20/20; `/agent` live, 30/12, over all passages read |
| 5 | Tool success rate | N/A | 1.00 (20/20) | **1.00** (20/20) | live, W22, and again in both runs on 30/12 |
| 6 | Cost per query | `/ask` $0.00017 | `/agent` $0.00044 | `/ask` **$0.00019–0.00024** · `/agent` **$0.00044** | live; `/agent` on the KPI-5 set |
| 7 | Latency p50 / p95 | `/ask` 2.75–3.08 / 3.3–3.5 s | `/agent` 2.90 / 6.05 s | `/ask` **3.0–3.1 / 3.7–5.6 s** · `/agent` **2.83 / 5.52 s** | live, one user; `/agent` on the KPI-5 set |
| 8 | Escalation rate | N/A | 0/20 | **0/20** approvals | live, W22 and 30/12 |

**A correction to KPI 1 for `/agent`:** the judge gave 0.35 and 0.55. In both runs it passed a refusal on a question the documents do answer
(`g013`), so I count 0.30 and 0.50. The `/ask` figures do not have this error.

**Under load** (`/ask`, before the neighbour change): p50 / p95 of 2.3 / 3.8 s at 5 users and 2.2 / 3.5 s at 50, with 0% errors
([wk22-load-test.md](../wk22-load-test.md)).

## Against the alternative architecture

Same 46 questions, two runs of each version, 30/12. KPIs 1–4 are on the golden set; KPIs 6 and 7 use the golden and tool questions together, so
they are higher than in the table above.

| # | KPI | Single agent (chosen) | Supervisor + 2 workers | Δ |
|---|---|---|---|---|
| 1 | Task success, corrected as above | 8 / 20 | 6 / 20 | −2 |
| 2 | Grounded response rate | 0.63 | 0.66 | +0.03 |
| 3 | Hallucination rate | 0.37 | 0.34 | −0.03 |
| 4 | Retrieval hit rate | 13.5 / 18 | 12.5 / 18 | −1 |
| 5 | Tool success rate | 20 / 20 | 20 / 20 | 0 |
| 6 | Cost per query | $0.00055 | $0.00060 | +9% |
| 7 | Latency p50 / p95 | 4.4 / 7.7 s | 7.8 / 17.3 s | +3.4 / **+9.6 s** |
| 8 | Escalation rate | 0 / 20 | 0 / 20 (no approval step built) | 0 |

**Conclusion:** the differences in KPIs 1–4 are within the variation between two runs of the same version. The latency difference is not.

## Each KPI: observations, trend and next step

| # | Observations | Trend | Recommendation |
|---|---|---|---|
| 1 | `/ask` answers 13 of 20, and 15 of 20 new questions. Judge accuracy is 2.90 against a target of 3.0. `/agent` is lower and varies by 4 questions between runs | Flat from W12 to DR #4, then 8 → 13 for `/ask` | Work on ranking, then on answers that go wrong with the right passage. Give the agent the same joined passages, with rules written first |
| 2 | Joining neighbouring passages gave `/ask` more to cite | Up for `/ask`; `/agent` was 0.51–0.60 in W20 | Measure `/agent` again after it gets the joined passages |
| 3 | The mirror of KPI 2, so a proxy. It misses a false claim that comes from a source | Down for `/ask` | Hand-label false statements on a sample |
| 4 | The search is unchanged; what reaches the model changed. The agent words its own queries and sometimes searches the web first (`g007`) | Flat since W12 | Try reranking or better queries on the 5 failing new questions |
| 5 | 20/20 in every run since W13, so the set is too easy to show a regression | At its ceiling | Write a harder set: paraphrases and two-tool questions |
| 6 | Joined passages added about $0.00004 to `/ask`. Both paths are far below the $0.002 cap | Slightly up for `/ask`, flat for `/agent` | None needed |
| 7 | Every figure before W22 came from one question at a time. The load test showed a p95 of 7.1 s at 50 users, fixed to 3.5 s | `/agent` flat; `/ask` p95 up slightly with longer prompts | Load-test `/agent` live, and repeat the `/ask` test with joined passages |
| 8 | Only an approval counts as an escalation. A weak answer is not sent to a person | Flat at 0 | Escalate when no passage scores above a threshold; fix the target first |

**Now verified:** the W21 coordination checks had never run on the golden set. In both single-agent runs of 30/12 they were on, and all 94 tool
steps ran, so they blocked nothing.

## Conclusions

1. **The decision stands on measurement:** the single agent answers at least as well as the team, and is much faster at the slow end.
2. **The largest gain in Phase 4 came from context, not from architecture.** Giving the model the text around each passage took `/ask` from 8 to 13 of 20.
3. **Next is ranking,** then answers that go wrong with the right passage, then the agent's own document answers.

## Rules (written before the runs: [wk22-rules.md](wk22-rules.md), [m4-rules.md](../experiments/m4-rules.md))

| Rule | Result | Pass |
|---|---|---|
| L1 · required load healthy | 0% errors, p95 3.5–3.8 s | ✓ |
| L3 · ceiling where predicted | nearly flat, at 6.8 req/s against a predicted 7–11 | ✗ as written |
| L4 · the fix | 4.2× throughput at 200 stub users; same passages | ✓ |
| K1 · KPI 5 ≥ 19/20, 0 false blocks | 20/20, 0 | ✓ |
| D1 · team answers better | 6 against 9 as judged; accuracy 2.17 against 2.55 | ✗ |
| D2 · team loses nothing elsewhere | faithfulness +0.03, page hits −1, tool choice 0 | ✓ |
| D3 · team is affordable | cost 1.09×, p95 2.2× | ✗ |

**Spend:** W22 before DR #4 $0.14; the neighbour change $1.47; the multi-agent experiment $1.33.

`pytest eval`: 27 passed, 1 skipped (it gates a new golden-set run). `pytest tests`: **623 passed**.
