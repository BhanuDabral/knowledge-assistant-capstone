# W20 activity — the role-design drill

My answers were written blind, before the answer key was opened. Grading against the key came afterwards.

The two failure modes: **role bleed** (a tool owned by more than one agent) and **coverage gap** (a needed tool
owned by nobody). A clean design has zero of each.

## Part 1 — diagnose the broken design

Needed tools: `{search_web, query_db, draft, fact_check, cite}`.

| Agent | Tools it owns |
|---|---|
| Researcher | `search_web`, `query_db`, `draft` |
| Writer | `draft`, `search_web`, `cite` |
| Editor | `revise` |

**(a) Role bleed: 2**

| Tool | Owned by | Problem |
|---|---|---|
| `search_web` | Researcher and Writer | Both agents can independently conduct research, causing duplicated work |
| `draft` | Researcher and Writer | Both agents can generate content, creating ambiguity over writing responsibility |

**(b) Coverage gap: 1**

| Tool | Problem |
|---|---|
| `fact_check` | Nobody owns factual verification, allowing inaccurate information to reach the final report |

`revise` is not in the needed set, so it is an extra tool: neither a role bleed nor a coverage gap.

## Part 2 — fix it

**(c) Corrected table**

| Agent | OWNS | Does NOT do | Hands off to |
|---|---|---|---|
| Researcher | `search_web`, `query_db` | Draft reports, generate citations or verify final claims | Writer, with collected evidence and source details |
| Writer | `draft`, `cite` | Conduct independent searches or perform final fact-checking | Editor for verification; Researcher for additional evidence |
| Editor | `fact_check` | Conduct fresh research or rewrite the report | Writer for corrections, or final output once verified |

Check: 5 needed tools, 5 assigned, each with exactly one owner. Role bleed 0, coverage gap 0.

**(d) Hand-off:** the Writer **delegates to the Researcher** when a fresh search is needed. The Researcher alone owns
`search_web`; letting the Writer call it would bring the role bleed back and weaken accountability.

**Score (Parts 1–2): 6/6.**

| Key's criterion (points) | My answer |
|---|---|
| Correct bleed list (2) | ✓ exactly `search_web` and `draft` |
| Correct gap (1) | ✓ exactly `fact_check`. `revise` is called an extra, not a problem, which avoids the key's "common miss" |
| A fix with zero bleed and zero gap, with three contracts (2) | ✓ every needed tool owned once, and each agent has owns / does not do / hands off to |
| The delegation answer (1) | ✓ delegate, not call the tool, with the reason |

One note: the key keeps `revise` with the Editor (`revise`, `fact_check`); my fix drops it. Both are zero bleed and
zero gap, because only the needed set is checked. Without `revise`, every correction goes back to the Writer, so the
smallest fix costs a round trip: one more hand-off and one more LLM turn. Keeping `revise` with the Editor is the
cheaper partition. It is still not a bleed, because `revise` and `draft` are different tools with different owners.

## Part 3 — pattern and capstone

**(e) Pattern: sequential pipeline.** Each stage depends on the previous stage's output, and the order is predictable.
A supervisor would add coordination overhead. A swarm is excessive when responsibilities are defined and
dependencies are predictable.

```mermaid
flowchart LR
    A[Researcher] -->|Evidence| B[Writer]
    B -->|Draft with citations| C[Editor]
    C -->|Verified| D[Final Report]
    B -.->|Additional research| A
    C -.->|Corrections| B
```

**Grade: Strong, without the bonus.** A pipeline with a reason is the key's preferred answer, and swarm is rejected
with a reason.
- **The bonus I missed:** the key's best answer adds that a fixed-order report is often better as **one agent with
  tools**. That is the W19 callback, and I made exactly that call on task #5 of the W19 drill ("research, write and
  edit a report" → Tier 1).
- **The dashed back-edges need a bound.** Writer → Researcher and Editor → Writer are conditional loops. In LangGraph
  they would be conditional edges with a revision limit. Without one, the Editor ↔ Writer loop is the same failure as
  g014 and g017 in my W20 runs, which looped until the step budget.

**(f) My capstone: Singapore AI Governance Knowledge Assistant (single agent with better tools, the W19 choice)**

| Tool group | Tools owned | Responsibility |
|---|---|---|
| Retrieval | `search_documents`, `get_passage_context`, `search_web` | Relevant internal passages, the context around them, and external information |
| Data and computation | `query_sql`, `calculate` | Structured metadata and arithmetic |
| Communication and escalation | `send_answer_email`, `escalate_to_human` | Deliver approved answers and open human-review tickets |

| New W20 tool | Purpose | Cleanly scoped? |
|---|---|---|
| `get_passage_context` | Neighbouring chunks or the rest of the section of a passage already found | Yes: `search_documents` discovers passages; this tool expands a known one |
| `escalate_to_human` | An internal review ticket when the agent cannot answer reliably | Yes: `send_answer_email` delivers an approved answer; this tool asks for a person on an unresolved question |

Check: 5 existing tools + 2 new = 7. Role bleed 0, coverage gap 0, no overlapping responsibilities.

**Grade: Strong.** The map matches the code: the seven tools in `src/agents/tools.py`, each in exactly one group.
Each new tool is scoped against the existing tool it could be confused with, which is the key's "same partitioning
discipline applied to one agent's tool set". Two notes:
- **`search_web` is grouped differently from ADR 0001 §27.** The ADR puts it under *outreach*, next to
  `send_answer_email` and `escalate_to_human`, because it is an egress tool: the query leaves the system and the
  result is untrusted. My answer groups it by function (retrieval). Both partitions have zero bleed and zero gap.
  The ADR groups by trust boundary, which is the one the defences use.
- **"No overlap" holds on paper, not fully at run time.** The W20 runs showed two overlaps that an ownership check
  cannot see:
  - `escalate_to_human` competes with the model's own prose decline. There were 0 escalations in 80 answers, but 5–6
    prose declines per run.
  - `get_passage_context` was used like a second search: g014 and g017 called it 2–3 times and hit the step budget.

  The checkers confirm who owns a tool, not how the model routes between tools. That is why the tools were measured
  before any default change (ADR §27).

**Overall band: Strong.** The diagnosis is exact, the fix has zero bleed and zero gap with contracts and the right
delegation, the pattern has a reason, and the capstone map is clean and matches the code. The one gap from the top
of the band is the "maybe one agent with tools" point on (e), which my own W20 result supports: the agent with better
tools did not beat the five-tool agent, so adding agents would not pay for itself either.
