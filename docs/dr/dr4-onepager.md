# DR #4 One-Pager: One agent or several?

**Bhanu Dabral** · Capstone Milestone 4 · Singapore AI & Data Governance Assistant · 30/12/2026

## What I evaluated

My assistant answers questions on 15 public AI and data-governance documents. One agent chooses among five tools. Should it become several agents? That
would need cross-domain routing, parallel tool execution or distinct reasoning chains. I have one corpus, only 2 of 26 test
questions have independent parts, and one prompt already picks the right first tool on 20 of 20 questions.

## The experiment I ran

I built a LangGraph supervisor with a retrieval worker and a tool worker, using the same model, tools, index and defenses as my agent. Each
version answered 46 questions twice: 20 golden, 20 tool and 6 multi-step. I fixed the rules first: the team had to answer
better, lose nothing elsewhere, and stay within 1.5 times the cost and p95 latency.

## What the KPIs say

| KPI | Single agent | Supervisor + 2 workers |
|---|---|---|
| Task success | 8 / 20 | 6 / 20 * |
| Grounded · hallucination rate | 0.63 · 0.37 | 0.66 · 0.34 |
| Retrieval hit rate | 13.5 / 18 | 12.5 / 18 |
| Tool success | 20 / 20 | 20 / 20 |
| Cost per query | $0.00055 | $0.00060 |
| Latency p50 / p95 | 4.4 / 7.7 s | 7.8 / **17.3 s** |
| Escalation | 0 / 20 | 0 / 20 |
| Multi-step, all facts found | 5 / 5 | 3 / 5 |

Means of two runs. * One team run is not judged yet. Single-agent successes exclude one wrong refusal per run that the judge passed.

## The decision

**I keep the single agent.** The team's p95 is 2.2 times as long, which fails my rule whatever the missing score is. The quality differences are
within noise, so I claim only that the team is not shown to be better. Cost rose just 9%; I had predicted about double.

## What the rejected alternative would have meant

- **Gains:** parallel work, and keeping the agent that reads documents away from the one that sends email. The retrieval worker also
  found two passages my agent missed.
- **New failures:** in both runs a worker's report left out two counts, the supervisor asked again, the budget ran out and the user got half an
  answer. That is a cascade. Deadlock is prevented by a limit of 3 hand-offs.
- **What I accept instead:** tools run in sequence, and one model is a single point of failure. Defenses are retries, timeouts, a circuit breaker,
  step and cost limits, injection filters and human approval. There is no fallback model yet.

## When I would revisit

- A second domain is added and over 20% of questions need both.
- Over 20% of questions have independent parts (8% today).
- First-tool accuracy falls below 18 of 20 on a harder set.

**Beyond this experiment:** document questions normally use the fixed RAG path, where task success rose from 0.40 to 0.65 this
milestone. Judge accuracy is 2.90, still under my 3.0 target. Ranking is next.
