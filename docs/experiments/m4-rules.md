# M4 multi-agent experiment: rules, written before the runs

Written on 2026-12-30, after the code and its offline tests and before any paid run. The runs are judged by these rules as written.

## The question

Should the assistant's agent become a supervisor with two workers? In W19 I answered no from a **model** of the cost
(`docs/wk19-comparison.md`). The DR #4 reviewer noted that the comparison was only modelled. This experiment builds the variant and runs it.

## What is compared

| | Single agent (shipped) | Supervisor + 2 workers |
|---|---|---|
| Code | `src/agents/graph.py`, as `/agent` runs it | `experiments/multi-agent/supervisor.py` |
| Who picks the tool | one model call sees all five tools | the supervisor picks a worker; the worker picks from its own tools |
| Who writes the answer | the model that read the passages | the supervisor, from the workers' reports |
| **Shared** | `gpt-4o-mini` at temperature 0, the same five tools, Qdrant collection, retry policy and injection layers, 4 tool calls per question | the same |

- **Runs:** two for each version. Each single run and team run go side by side, so both meet the same network conditions.
- **Questions, 46 per run:** the 20 golden questions, the 20 labelled tool questions (KPI 5) and the 6 multi-step questions from W17.
  The multi-step set gives the team its best chance.
- **Not changed for either version:** `/ask`, prompts of the shipped agent, k, the index. `/ask` is the fixed RAG path and takes no
  part; its numbers are shown only for reference.

**Where the team is favoured on purpose:** its cost cap is $0.004 against $0.002, so that a limit sized for one agent does not cut
it off. When its budget runs out, it returns the last worker's report.

## Rules (means of two runs)

| # | Rule | Set |
|---|---|---|
| D1 | **Better answers:** task success rises by at least 2 questions, or judge accuracy by at least 0.25; and at most 1 question gets worse (succeeds in both single runs, fails in both team runs) | 20 golden |
| D2 | **No loss elsewhere:** faithfulness not more than 0.05 lower, page hit not more than 1 question lower, tool selection not more than 1 question lower | 20 golden, 20 tool |
| D3 | **Affordable:** cost per query and p95 latency at most 1.5 times the single agent's | 40 golden and tool |

**Decision, fixed now:** adopt the team only if D1, D2 and D3 all pass. Otherwise keep the single agent: with equal results, the
simpler system wins. If D1 passes and D3 fails, the report must say that the team answers better and what that costs.

The bars are the ones used in W20 (`docs/kpi/wk20-rules.md`), where judge accuracy moved by up to ±0.25 between identical runs.

## Predictions

- **Model calls:** 4.05–5.05 per tool question against about 2.05, as modelled in W19.
- **Cost:** 1.9–2.4 times the single agent's. I expect the low end, because worker prompts are shorter.
- **Answers:** no gain beyond noise on the golden set, because both versions read passages from the same search.
- **Multi-step questions:** this is where a gain is most likely (W17: the single agent got 4 of 6 by hand).

## Reported, not gated

The multi-step results (6 questions are too few for a rule), checked by hand; model calls; hand-off mistakes; answers cut short; and the
W20 single-agent runs, as a check that the baseline repeats.

## Smoke test (2 questions per set, before the full runs; the rules above are unchanged)

- Both versions work end to end. Spend: $0.007.
- The first question of a run took 14–15 s in both, because the personal-data detector was loading. The runner now loads it first.
- The team cost about the same per question as the single agent, not twice as much. The prediction above stays as written.

## Spend plan

| Step | Estimate |
|---|---|
| Smoke test: 2 questions of each set for each version | $0.01 |
| Answers: 4 runs of 46 questions | $0.20 |
| Judge (task success): 4 runs of 20 | $0.32 |
| RAGAS faithfulness only: 4 runs of 20 | $0.90 |
| **Total** | **about $1.45; I stop and ask at $2.00** |

## Results (added after the runs; the rules above are unchanged)

| Step | Actual cost |
|---|---|
| Smoke test | $0.007 |
| Answers: 4 runs of 46 questions | $0.112 |
| RAGAS faithfulness: 4 runs | $0.909 |
| Judge: 4 runs of 20 | $0.302 |
| **Total** | **$1.33** |

An interrupted first attempt at the last judge pass may have added up to $0.08; it is not in the total.

**Rules:** D1 fails (task success 6 against 9, accuracy 2.17 against 2.55), D2 passes, D3 fails (p95 2.2 times). The single agent is kept.

**Predictions against results:** model calls 4.2 (predicted 4.05–5.05, right). Cost 1.09 times (predicted 1.9–2.4, wrong). No golden-set gain (right). The multi-step questions were where I expected a gain, and the team did worse on them. Full report: [m4-multi-agent.md](m4-multi-agent.md).
