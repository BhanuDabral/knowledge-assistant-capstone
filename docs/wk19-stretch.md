# W19 stretch · A real multi-agent case study: Anthropic's research system

Source: Anthropic Engineering, "How we built our multi-agent research system", 13 June 2025
(https://www.anthropic.com/engineering/multi-agent-research-system). Read 29/12/2026.

## What they built
- **Shape:** an orchestrator–worker system. A lead agent plans the research, saves its plan to memory, and spawns
  subagents that search in parallel. A citation agent attributes the claims at the end.
- **Models:** the lead is Claude Opus 4 and the subagents are Claude Sonnet 4.
- **Effort scales with the query:**
  - simple fact-finding: one agent with 3–10 tool calls;
  - direct comparisons: 2–4 subagents;
  - complex research: more than 10 subagents.
- **Parallel work:** the lead starts 3–5 subagents at once, and each subagent calls several tools in parallel.

## Did multi-agent buy them something one agent + better tools couldn't?
**Yes, for their task.** Three properties do the work, and they are the ones W19's framework puts in Tier 2–3:
- **Breadth-first, independent directions.** Their example was finding the board members of every IT company in
  the S&P 500. A single agent searched sequentially and failed; the multi-agent system split the list.
- **More context than one window holds.** Each subagent explores in its own context, and the lead only sees the
  condensed results.
- **Real parallelism.** The post says it cut research time by up to 90% on complex queries.

On their internal research eval, the multi-agent system beat single-agent Opus 4 by 90.2%.

## What it cost, in their words
- **Tokens:** "agents typically use about 4× more tokens than chat interactions, and multi-agent systems use about
  15× more tokens than chats." In their BrowseComp analysis, token usage alone explained 80% of the performance
  variance. Much of the gain is from spending more.
- **Where it is not a good fit:** domains where agents must share the same context or have many dependencies. They
  write that "most coding tasks involve fewer truly parallelizable tasks than research".
- **Engineering challenges they list:**
  - compounding errors in long-running, stateful agents (durable execution, resuming from checkpoints);
  - non-deterministic debugging (full production tracing);
  - deployments while agents are mid-task;
  - a synchronous lead that waits on each batch of subagents;
  - early prompts that spawned 50 subagents for simple queries;
  - evaluation of runs that take different valid paths (an LLM judge with a rubric, plus human testing).

## What this means for my capstone
Their task has every property mine lacks:
- **Breadth:** 24 of my 26 measured questions need one worker, not twenty parallel directions.
- **Context size:** the corpus is 15 publications, and a question needs 4–5 passages, so nothing outgrows one
  context window.
- **Budget:** my cost cap is $0.002 per question. A 15×-token design would not fit under it.

Two of their lessons apply to a single agent too, and the capstone already follows them:
- **Rewrite tool descriptions and test them.** Their tool-testing agent cut task completion time by 40%; the W13
  tool clinic tuned mine (KPI 5 20/20).
- **Trace everything, and resume rather than restart.** These are the typed `/agent/stream` events and the W17
  checkpointed approval gate.

Their case confirms the W19 rule rather than contradicting it. Multi-agent paid off for parallel, breadth-first work
that outgrows one context. Mine is sequential and bounded: one agent with better tools.
