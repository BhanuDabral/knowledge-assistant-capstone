# ADR 0005: Multi-agent decision — stay with a single agent

- **Status:** v1 (Locked at M4)
- **Date locked:** 2026-12-30
- **Author:** Bhanu Dabral
- **Related:** ADR 0001 §26 (the W19 path decision, made on a cost model) and §29; ADR 0004 (the tools); ADR 0007 (the graph);
  ADR 0009 (failure defenses); [experiment report](../experiments/m4-multi-agent.md)

## 1. Context

The assistant answers questions about 15 public Singapore AI and data-governance documents. `/ask` is a fixed RAG path. `/agent` is one LangGraph
agent that chooses among five tools. Phase 4 asks whether `/agent` should become several agents.

In W19 I answered no, from a model of the cost. The DR #4 reviewer noted that the comparison "remains modelled". For M4 I built the
multi-agent version and ran it.

## 2. Decision

**Single agent. The capstone does not adopt a multi-agent architecture.** The supervisor-worker version stays in `experiments/multi-agent/`, and
the app does not import it.

## 3. Rationale

Three conditions would justify several agents. I checked each one against my scope:

| Condition | In this capstone | Applies? |
|---|---|---|
| **Cross-domain routing:** questions that span separate knowledge bases | One corpus on one subject | No |
| **Parallel tool execution:** independent work that can run at the same time | 2 of 26 test questions have two independent parts. The rest need one tool, or a chain where a count feeds a calculation | Rarely |
| **Distinct reasoning chains:** question types that need different prompts or models | Tool descriptions already pick the right first tool on 20 of 20 questions, with one prompt and one model | No |

The experiment then tested the conclusion instead of assuming it.

## 4. Experiment results

A supervisor with a retrieval worker and a tool worker, against the shipped agent: same model, tools, index and defenses; two runs of 46 questions each;
rules fixed before the runs.

| KPI | Single agent | Supervisor + 2 workers |
|---|---|---|
| Task success, of 20 | 9 (8 after removing one judge error per run) | 6 (one of two runs judged) |
| Faithfulness | 0.63 | 0.66 |
| Right page read, of 18 | 13.5 | 12.5 |
| Right first tool, of 20 | 20 | 20 |
| Cost per query | $0.00055 | $0.00060 |
| Latency p50 / p95 | 4.4 / 7.7 s | 7.8 / **17.3 s** |
| Multi-step questions with all facts found, of 5 | 5 | 3 |

- **The rules reject the team.** It had to be better, no worse elsewhere, and at most 1.5 times the cost and p95. Its p95 is 2.2 times.
- **Quality did not improve either.** The team succeeded on 6 questions in both runs. The rule asked for at least 2 more than the single agent, and it got
  3 fewer. The sets are small, so I claim only that the team is not shown to be better.
- **Cost is not the reason.** It rose 9%, not the 1.9–2.4 times I modelled in W19.

## 5. Alternatives considered

| Alternative | Verdict |
|---|---|
| **Supervisor + retrieval worker + tool worker** | Built and tested; rejected on the results above |
| **Planner-executor** | Partly in place: the single agent makes an advisory plan when a question needs two kinds of tool (ADR 0008). A separate planning agent adds a call to every question, and the single agent already finds the facts for all 5 checkable multi-step questions |
| **CrewAI or AutoGen** | Not tested here. They change how agents are written, not the extra model calls or the hand-offs, which are what failed |
| **One agent with better tools** | Tested in W20: accuracy unchanged, cost ×1.60. Off by default (ADR 0001 §27) |

## 6. Trade-offs accepted

By staying with one agent I give up:

- **Parallel work.** Tools run one after another. On this scope that affects 2 of 26 questions.
- **Isolation by design.** In the team, the agent that reads documents cannot send email. The single agent relies on checks instead: three injection
  layers, an allow-list and human approval.
- **A few hard searches.** The retrieval worker found passages that the single agent missed on two golden questions.
- **Independent scaling and models** for each role.

### Failure modes on both sides

| Multi-agent adds | In my experiment |
|---|---|
| **Cascade:** one agent's poor output becomes the next one's input | Seen. A report without its two counts led to a second hand-off, an exhausted budget and half an answer |
| **Lost context** at the hand-off | Seen. The worker did not know what the supervisor knew, and gave up |
| **Deadlock or endless hand-offs** | Not seen. Only one agent runs at a time, with at most 3 hand-offs and 4 tool calls |
| **Harder debugging** | Three prompts and the messages between them, instead of one trace |

| The single agent has | Defense | Gap |
|---|---|---|
| **One point of failure:** if the model is down, everything stops | Client retries; the team has the same weakness, three times per question | No fallback model for `/agent`; it is a candidate for M6 |
| Slow or failing tools | Timeouts, retries for repeatable tools, circuit breaker | — |
| Loops and runaway cost | 4 tool calls, $0.002 per question, repeat-call check | A question can end with a partial answer |
| Injected instructions reaching the agent that can act | Three injection layers, allow-list, human approval | A false claim in a trusted document passes |
| One prompt for everything, harder to keep clear as tools grow | Tool choice measured on 20 questions | The set is at its ceiling (20 of 20) |

## 7. Conditions for revisiting

I would reopen this decision, with the same rules and scripts, if any of these happens:

1. **A second domain:** another corpus is added, such as another country's regulations or a company's internal policies, and more than 20% of real
   questions need both.
2. **Parallel work becomes common:** more than 20% of questions have two or more independent parts. Today it is 2 of 26 (8%).
3. **Tool choice degrades:** right-first-tool falls below 18 of 20 on a harder question set, or the agent grows past about 8 tools.
4. **A role needs its own model,** or an injection gets past all three layers and separation would have stopped it.

Any new version must also keep p95 within 1.5 times the single agent's.
