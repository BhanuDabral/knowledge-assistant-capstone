# W19 activity — the refactor drill

My answers were written blind, before the answer key was opened. Grading against the key came afterwards.

## Part 1 — refactor the customer-support design

Proposed architecture: one customer-support agent with four specialised tools.

| Single-agent tool | Description |
|---|---|
| `search_knowledge_base(query)` | Retrieves relevant FAQs, product information and troubleshooting guides |
| `get_customer_account(customer_id)` | Retrieves customer profile, subscription and account details |
| `get_order_status(order_id)` | Retrieves order details, payment status and delivery information |
| `get_refund_policy(product_category)` | Retrieves applicable refund rules, eligibility criteria and return timelines |

| Removed agent | Replacement |
|---|---|
| Supervisor agent | The single agent selects the appropriate tools based on user intent |
| Lookup agent | `search_knowledge_base()` and `get_refund_policy()` |
| Account agent | `get_customer_account()` and `get_order_status()` |
| Reply agent | The single agent generates the final response using tool results |

**Why this is simpler:** removing agent-to-agent hand-offs reduces LLM calls, latency, token costs, context loss
and coordination complexity. One agent keeps the conversation context throughout the request.

**Score: 5/5.**

| Key's criterion (points) | My answer |
|---|---|
| The two doer agents become tools (2) | ✓ Lookup → `search_knowledge_base`, Account → `get_customer_account` + `get_order_status`. The key accepts 2–3 cleanly scoped tools and names exactly this split of account and order |
| Supervisor **and** Reply removed, with the reason (2) | ✓ Routing is the agent's own tool choice, and the reply is the agent's own output. No router tool and no reply tool (the "tool costume" the key warns about) |
| The hand-offs disappear (1) | ✓ named, with the cost, latency and context-loss reasons |

One note: the key collapses the design to 2 tools, and mine has 4. `get_refund_policy` is a lookup into the same
knowledge base, so `search_knowledge_base` could serve it. That is fine-grained rather than wrong, but every extra
tool is one more description for the model to choose between.

## Part 2 — tier the seven tasks

| # | Task | Tier | Why |
|---|---|---|---|
| 1 | Answer HR questions from policy documents | **1** | A bounded retrieval-and-answer workflow can be handled by one agent |
| 2 | Generate three marketing taglines in parallel and select the best | **2** | Independent generation tasks can run concurrently before one agent evaluates the results |
| 3 | Research bot that crawls sources autonomously all day | **3** | Persistent, autonomous research requires independent operation and ongoing decision-making |
| 4 | Look up order status and explain the refund policy | **1** | One agent can retrieve order details and apply the relevant refund policy |
| 5 | Research, write and edit a report | **1** | Each stage depends on the previous output within a bounded workflow |
| 6 | Independent teams owning billing and support bots | **3** | Separate ownership, specialised responsibilities and independent operation justify multiple agents |
| 7 | Summarise a document and email the summary | **1** | A sequential workflow requires one agent with an email tool and human approval before sending |

**Score: 7/7.** Every tier matches the key, each with a sound reason, and the four Tier 1 tasks are all placed in
Tier 1.

- **#5**, the headline W19 trap, is avoided: research, write, edit is steps, not agents.
- **#2**: correct, and the reason keeps a single agent doing the selection. The key adds that the fan-out itself is
  one agent making three calls, not three agents.
- **#3** is one of the key's two judgement calls, and Tier 3 for open-ended autonomy is accepted. The key's strongest
  answers add that *persistence alone is not the trigger*. One persistent agent with tools can crawl all day; it
  only becomes multi-agent when sub-roles diverge (a crawler, a summariser and a critic running independently).
- **#6** is the other judgement call, and the ownership reason is the key's. For full nuance, the key also wants it
  said that each bot is internally Tier 1: two independent single agents split for an organisational reason, not a
  technical one.
- **#7**: adding human approval before sending goes beyond the key. It is the W17 approval gate.

## Part 3 — the capstone

> My Singapore AI Governance Knowledge Assistant is **Tier 1** because each user request follows a bounded workflow
> that a single agent can complete without independently operating specialist agents. The existing tools
> `search_documents()`, `query_sql()`, `calculate()`, `search_web()` and `send_answer_email()` (with human approval)
> provide all the capabilities required to replace the proposed supervisor, documents, data and outreach agents.

**Grade: Strong.** It names a tier, gives one deciding reason (bounded, sequential), and names the tools that replace
each tempted agent. That is the Part 1 move applied to this project, and it matches ADR 0001 §26. The measured
numbers from `docs/wk19-comparison.md` would make the reason concrete: 2.31 LLM calls per question, and 24 of 26
questions would use only one worker.

**Overall band: Strong.** The refactor has Supervisor and Reply removed for the right reasons, the tiers are 7/7
with four Tier 1, and the capstone has a tier, a reason and replacement tools. The one gap from the top of the
band: on #3 and #6, name *why* they are Tier 3 beyond persistence and ownership (diverging roles; two internally
Tier 1 bots).
