# W19 · Single-agent refactor · Singapore AI-governance knowledge assistant

Lab step 2. The supervisor + three workers from `docs/wk19-multi-agent-design.md`, refactored into one agent with
better tools. This is the agent that is already built (W13–W18). Every worker's job maps onto a tool it already
has, and the supervisor's two jobs, routing and synthesis, are the router's tool choice and its final answer.

| Tool name | Description (for the model, first line) | Args (schema) | Replaces which agent's job |
|---|---|---|---|
| `search_documents` | Search the 15 Singapore AI and data-governance publications and return the most relevant passages, each with its chunk id | `query: str`, `k: int`, `publisher: Literal[PDPC, IMDA, MAS, AI Verify Foundation & IMDA] \| None`, `min_year: int \| None` | Documents worker |
| `query_sql` | Run a read-only SQL SELECT against the document-metadata table and return the rows | `sql: str`, `purpose: str` | Data worker (facts about the documents) |
| `calculate` | Evaluate an arithmetic expression and return the numeric result | `expression: str` | Data worker (arithmetic) |
| `search_web` | Search the public web and return short snippets, only when the answer is not in the publications | `query: str`, `max_results: int` | Outreach worker (outside world) |
| `send_answer_email` | Send a written answer to an internal team; approval-gated | `to: Literal[compliance-team, risk-team, data-protection-officer]`, `subject: str`, `body: str` | Outreach worker (delivery) |
| *(none: function calling)* | The router picks the tool from the descriptions above | — | Supervisor: decompose and route |
| *(none: final answer)* | The router's last call writes the answer from the tool results in its one context | — | Supervisor: synthesise |

All five have typed `Args` and `Output` models, return a `ToolResult` with an error type, and declare
`idempotent` / `has_side_effects`. Retries, timeouts and the circuit breaker read those flags (ADR 0004 Part A).

## Compared to my current W18 agent
- **Tools I already have:** all five above, with descriptions tuned in the W13 tool clinic.
- **New tools I'd add to match the multi-agent functionality:** **none.** The multi-agent design gives each worker a
  subset of these same tools. It adds no capability, only coordination.
- **Coordination removed:**
  - the supervisor's decompose call and synthesis call;
  - two hand-offs per worker (dispatch and return);
  - three worker prompts;
  - a step and cost budget shared across agents;
  - an approval gate that would have to pause two agents;
  - four traces per question that would need joining.

  What is left is one context, one loop, one trace, and one set of deterministic guard nodes.
- **What the multi-agent design would have bought, and how the single agent covers it:** keeping untrusted passages
  away from the agent that can send email. The single agent covers this with code: separation markers and
  quarantine on tool output, an allow-list checked before approval, an output filter on egress arguments, and the
  approval gate (W18, live 5/5).

## Better tools for the single-agent path (W20–22 candidates, chosen in W20)

These come from measured weak spots, not from the multi-agent design:

| Candidate | Why (measured) | Kind |
|---|---|---|
| `get_passage_context(chunk_id, window)`: return the chunks either side of a cited passage | KPI 1 task success is 0.40, and retrieval targeting is the constraint: lists split from their lead-in (DR #2 staged plan, ADR 0001 §19) | new tool |
| Answer-confidence route to a person | Open item M3.9-1: no numeric confidence score escalates an answer today | guard node, not a tool |
| Input-side injection patterns; markdown link and image check on the answer | Open items M3.9-2 and M3.9-3 | guard code |

## The refactor in one line
> Instead of a supervisor + 3 workers, one agent with search_documents, query_sql, calculate, search_web and
> send_answer_email does the same job with one context and no cross-agent coordination: 2.31 LLM calls per
> question instead of 4.4–5.5 (`docs/wk19-comparison.md`).
