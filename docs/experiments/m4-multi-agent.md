# Multi-agent variant: KPI comparison

**Question:** should the capstone's agent become a supervisor with a retrieval worker and a tool worker?
**Answer: no.** The team was no better on any answer measure I can defend, and its slowest answers took 2.2 times as long.

Run on 2026-12-30, two runs of each version, 46 questions per run. Code: [`experiments/multi-agent/`](../../experiments/multi-agent/README.md).
Rules, written before the runs: [m4-rules.md](m4-rules.md). All numbers, per run and per question:
[m4-compare.md](../eval/runs/m4-compare.md). Decision: [ADR 0005](../adr/0005-multi-agent-decision.md).

> **One gap.** The OpenAI account ran out of credit before the last step, so the judge has scored **one** of the two team runs. Task
> success for the team is therefore from one run. The decision does not depend on it: rule D3 fails without the judge, and all
> three rules had to pass.

## Side by side

| KPI | Single agent | Supervisor + 2 workers | Δ |
|---|---|---|---|
| 1. Task success (judge) | 9 / 20 (7 and 11) | 6 / 20 (one run judged) | −3 |
| · without wrong refusals (see below) | 8 / 20 (6 and 10) | 6 / 20 (one run judged) | −2 |
| 2. Grounded response rate (RAGAS faithfulness) | 0.63 | 0.66 | +0.03, within noise |
| 3. Hallucination rate (1 − faithfulness) | 0.37 | 0.34 | −0.03, within noise |
| 4. Retrieval hit rate (right page read) | 13.5 / 18 | 12.5 / 18 | −1 |
| 5. Tool success rate (right first tool) | 20 / 20 | 20 / 20 | 0 |
| · tool steps that ran without error | 100% | 95.6% | −4.4 pp |
| 6. Cost per query | $0.00055 | $0.00060 | +$0.00005 (+9%) |
| 7. Latency p50 | 4.4 s | 7.8 s | +3.4 s |
| 7. Latency p95 | 7.7 s | 17.3 s | **+9.6 s (2.2×)** |
| 8. Escalation rate | 0 / 20 | 0 / 20 | 0; the team has no approval step |
| Model calls per question | 2.2 | 4.2 | 1.9× |
| Multi-step questions with all facts found, of 5 checkable | 5 | 3 | −2 |

Means of two runs unless stated. KPIs 1–4 use the 20 golden questions (18 have an expected page). KPI 5 uses the 20 labelled tool
questions. Cost, latency and calls use both sets. The single agent's figures are from the same day and the same questions, not from M3.

## The rules

| Rule | Needed | Measured | Result |
|---|---|---|---|
| D1: better answers | +2 task successes, or +0.25 judge accuracy | first team run: 6 against a mean of 9; accuracy 2.20 against 2.55 | **Open.** To pass, the second team run would need 16 of 20, or accuracy 3.40 |
| D2: no loss elsewhere | faithfulness, page hits and tool selection hold | +0.03, −1, 0 | Pass, with page hits exactly at the limit |
| D3: affordable | cost and p95 at most 1.5× | cost 1.09×, **p95 2.2×** | **Fail** |

**Decision by the rules: keep the single agent.**

## Observations

**Where the time goes.** A document question takes the team four model calls in a row (route, search, report, answer). The single agent takes two.
The answer is also written twice: once as the worker's report and once by the supervisor.

**Cost barely moved, and my forecast was wrong.** In W19 I modelled 1.9–2.4 times the cost. The number of calls came out as modelled (1.9×),
but I had assumed that every call costs the same. The single agent sends about 1,500 tokens of instructions and tool descriptions with each call;
the supervisor sends about 390, the retrieval worker 530 and the tool worker 1,070. Cost is not the argument against the team. Latency is.

**What the split broke** (each happened in both team runs):

| Failure | What happened |
|---|---|
| Detail lost in a hand-off, then the budget ran out (`ms_3`) | Asked for two counts and their sum, the worker reported only the sum, 11. The supervisor asked again for the two counts, the 4-call budget ran out, and the user got half an answer |
| Lost context (`ms_4`) | The tool worker looked for a document titled "FEAT principles", found nothing and reported that. The single agent made the same first attempt, then searched for "FEAT" and found the year, 2018. It also named 2022, the year of two related documents |
| A wrong route the worker cannot repair (`g007`) | Both versions first took the MindForge question to the web. The single agent switched to the documents in one of two runs. The tool worker has no document search, so the team never did |
| Giving up early (`g014`) | The worker searched once and reported "not listed". The single agent searched again and found the five roles, in both runs |

**Where the team did better.** On `g013` it found the right passage and answered in both runs. The single agent searched three times
and said it could not find it. On `g004` the worker searched twice and reached the right page, which the single agent missed.

**The judge made one mistake, in the single agent's favour.** It passed the single agent's "I could not find it" on `g013` in both runs, although the
documents contain the answer. The second row of the table removes it. None of the earlier stored runs, including the
`/ask` result of 13 of 20, has this error.

## Conclusion

The team made no answer KPI measurably better, answered two of five multi-step questions worse, and more than doubled the slowest response
times. **The single agent is retained.** The multi-step questions were the team's best chance, and that is where it lost
detail between agents.

## Limits

- **Small sets:** 20 golden and 6 multi-step questions. The single agent's own two runs differ by 4 successes, so a gap of 2 or 3 is not proof
  that the team is worse. The claim is only that it is not shown to be better.
- **One version of the team.** Its prompts are a first version. A better report format could fix `ms_3`. It would not remove the two extra model calls.
- **No parallel workers.** Two of the 26 tool and multi-step questions could use them (`docs/wk19-comparison.md`).
- **Web search was offline** for both versions, so `ms_5` could not be answered in full by either.
- **This tests `/agent`, not `/ask`.** Document questions in the app normally go to `/ask`, which answers 13 of the 20.

## Reproduce

Commands and costs are in the [experiment README](../../experiments/multi-agent/README.md). `compare` is free. Spend is in [m4-rules.md](m4-rules.md).
