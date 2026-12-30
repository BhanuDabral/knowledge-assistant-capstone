# W19 · Cost + complexity comparison · Singapore AI-governance knowledge assistant

> **Run on 30/12/2026:** a supervisor with two workers was built and measured
> ([m4-multi-agent.md](experiments/m4-multi-agent.md)). The call count below was right (1.9×). The cost was not: it rose 9%, not 1.9–2.4 times,
> because this model charges every call the same and the team's calls are shorter.

Lab step 3. **Honest numbers, on the capstone's own traces.** `python -m scripts.multiagent_compare` applies W19
Notebook 1's call-count method to the questions the agent actually ran: 20 single-tool KPI-5 questions (M3) and 6
multi-step questions (W17). It costs $0 because it makes no model calls. Full tables, including per question and
the 2-worker variant: `docs/eval/runs/wk19-multiagent-compare.md`. Model tests: `tests/test_multiagent_compare.py`.

Cost per call, measured on the same rows: **$0.000212 per LLM call** (gpt-4o-mini; $0.00049 per question over 2.31
calls). The query embedding is included and is under 1% of it. The template asks for the same $/call in both
columns.

## Expected LLM calls per query (26 distinct questions)

| | Multi-agent (supervisor + 3 workers) | Single-agent + tools (built) |
|---|---|---|
| Supervisor / planning calls | 1 decompose + 1 plan per active worker (1.08 workers per question) | — (0 plans on these runs) |
| Worker / tool calls | 1.31 (each worker's tool-calling decisions) | 1.31 |
| Hand-off / synthesis calls | 1 return per active worker + 1 synthesis | — (the final answer is the 1 remaining call) |
| **Total calls per query** | **4.38 – 5.46** (lean: worker plans inside its first call – full: notebook model) | **2.31** |
| **Cost per query** (calls × $0.000212) | **$0.00093 – $0.00116** | **$0.00049** |
| **Multiplier** (multi ÷ single) | **1.9–2.4×** | 1× |

By set:

| Set | Single calls/q | Multi calls/q | Multiplier |
|---|---|---|---|
| KPI-5, 20 single-tool questions | 2.05 | 4.05 – 5.05 | 2.0–2.5× |
| Multi-step, 6 questions, plan off | 3.17 | 5.50 – 6.83 | 1.7–2.2× |
| Multi-step, same 6, plan always (single agent pays 1 plan call) | 4.50 | 5.83 – 7.17 | 1.3–1.6× |

- **The multiplier is worst on the simplest questions.** A one-tool question pays the whole supervisor overhead
  (decompose + dispatch + return + synthesise) for one tool call. Notebook 1 exercise 1 showed the same thing.
- **More workers cost more.** Supervisor + 2 workers comes to 4.35–5.38 calls, against 4.38–5.46 with 3 workers.
  The splits rarely matter, because 24 of the 26 questions need one worker.
- **Planning narrows the gap but never closes it.** The single agent's plan call plays the supervisor's decompose
  role, but the multi-agent design still pays the hand-offs. Across 0–6 tool calls, with and without a plan, there
  is no break-even (tested in `tests/test_multiagent_compare.py`).

## Complexity estimate

| Dimension | Multi-agent | Single-agent + tools |
|---|---|---|
| Number of agents | 4 (supervisor + 3) | 1 |
| Prompts to maintain | 4 | 1 |
| Message paths (places to break) | 6 (a dispatch and a return per worker) | 0 |
| Debug surface | 4 traces per question, joined by id; 3.2 hand-offs per question to inspect | 1 trace (the typed `/agent/stream` events) |
| Guard rails | placed again per agent: shared step and cost budget, approval pausing two agents, memory kept out of workers | once, as graph nodes (pii_check, step_limit, cost_limit, approval, reflect) |
| New failure modes | coordination errors, role drift, message loss, a worker timing out mid-plan, budget overrun across agents | none new |

## Latency note

Proxy: calls on the critical path × **1.90 s**, the measured seconds per single-agent call (wall time divided by
calls; tool time included).

| | Seconds per question |
|---|---|
| Single agent (measured mean) | 4.4 |
| Multi-agent, workers one after another | 8.4 |
| Multi-agent, workers in parallel (best case) | 8.1 |

Parallel workers barely help. Only 2 of the 26 questions have two workers to run at once, and the supervisor's
decompose and synthesise calls always sit on the critical path.

## Verdict

> On my capstone, multi-agent costs ~1.9–2.4× (about $0.0009–0.0012 per question instead of $0.00049) and roughly
> doubles latency. It adds 3 agents and 6 message paths of complexity. In return it buys one structural property,
> keeping untrusted passages away from the email-sending agent, which the single agent already gets from
> deterministic, tested code. One agent with better tools.

**Limits:**
- The multi-agent numbers come from a model, not a run, because the design is paper only.
- Worker prompts would be shorter than the single agent's and the synthesis prompt longer. The same $/call is
  applied to both, as the template asks.
- The sets are small (26 questions) and contain no email request.
