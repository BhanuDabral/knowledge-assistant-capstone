# W21 activity — the coordination-failure drill

I answered Parts 1–2 before the answer key was opened, and grading against the key came afterwards. Part 3 was
written after this week's defenses were built, and it links to them, so it describes the design already in the
repo rather than a blind proposal.

Vocabulary:
- **Failure modes:** deadlock (mutual wait), cascade (a bad output propagates), circular delegation (an A → B → A loop).
- **MAST categories:** specification/design, inter-agent misalignment, task verification.

## Part 1 — diagnose six broken traces

| # | Symptom | Failure mode | MAST category | Defense |
|---|---|---|---|---|
| 1 | A waits for B and B waits for A | Deadlock | Specification/design | Timeout + abort, so nothing waits forever |
| 2 | The summariser uses an empty research result | Cascade | Task verification | Validate the output; reject empty results before summarising |
| 3 | The supervisor keeps routing to the same worker | Circular delegation | Specification/design | Max-depth guard, a repeated-call check and a graceful stop |
| 4 | Two workers overwrite the same `answer` field | Race condition (lost update) | Specification/design | A lock with a write-once rule, so nothing is overwritten |
| 5 | Worker B ignores A's finding and gives a conflicting result | Conflicting outputs | Inter-agent misalignment | An explicit conflict-resolution rule, or arbitration |
| 6 | The aggregator accepts a malformed worker output | Cascade | Task verification | Validate the output against a schema before aggregating |

Rows 4 and 5 go beyond the three named modes: a lost update and conflicting outputs describe them more precisely.

**Score: 5.5/6.**

| Row | Key | My answer |
|---|---|---|
| 1 | deadlock · inter-agent misalignment · timeout + abort | ✓ mode and defense. My MAST call (specification/design) differs from the key's, but the key accepts close calls and treats MAST as secondary |
| 2 | cascade · task verification · validate before passing | ✓ |
| 3 | circular delegation · specification/design · max-depth guard | ✓ (the repeated-call check is an extra the capstone also has) |
| 4 | last-write-wins · specification/design · **namespace per worker / reducer** | **½**: the mode is right, but the defense is not. A lock with write-once keeps the first answer and silently drops the second worker's work, so one contribution is still lost. The symptom asks for *both* to survive: a reducer or one key per worker. A lock is Part 2b's answer, where the two writers compete for one slot that should hold one value |
| 5 | inter-agent misalignment · explicit hand-off + conflict-resolution rule | ✓ the conflict rule. The key also names an explicit hand-off: B never used A's finding, so A's output should be an input B must read |
| 6 | missing verification (→ cascade) · task verification · validate / structured-output check | ✓ |

## Part 2 — the communication mechanism and the primitive

**(a) A reducer.** It defines how parallel updates combine, so an append reducer keeps all three workers' findings:

```python
from typing import Annotated, TypedDict
import operator

class AgentState(TypedDict):
    findings: Annotated[list[str], operator.add]
```

Workers A, B and C return `["Finding A"]`, `["Finding B"]` and `["Finding C"]`, and the merged state is all three.
With a plain field, LangGraph raises a concurrent-update error when several workers write it in the same step.

**(b) A lock**, when two workers compete to write the same `final_answer` slot. It gives mutual exclusion, and a check
inside the lock stops an answer that is already final from being overwritten. **If a worker can crash mid-write**, use
a **lease** with an expiry, plus atomic writes and protection against stale writers, so another worker can take over
after the expiry instead of waiting forever.

| Primitive | When to use |
|---|---|
| Lock | only one worker may use a shared resource at a time |
| Lease | exclusive ownership must expire if the holder disappears |
| Consensus | several participants must agree on one value |
| Arbitration | a designated authority chooses between conflicting results |

**(c) No.** Two agents in one LangGraph app talk through shared state, graph edges, subgraphs and hand-offs. A2A
(Agent-to-Agent) is for independently deployed agents that need a standard way to discover capabilities, delegate and
exchange results across application or framework boundaries. Example: a LangGraph support agent delegating to a
separately hosted billing agent built with another framework.

**Score: full marks.**

| Key's criterion | My answer |
|---|---|
| (a) reducer, and why a plain field fails | ✓ including LangGraph's concurrent-update error |
| (b) lock **and** the lease upgrade for the crash case | ✓ both, plus stale-writer protection: a writer whose lease has expired must not be able to commit late, which goes beyond the key |
| (b) consensus / arbitration are overkill | ✓ implied by the table (they are for agreement or disagreement, not a write conflict); not said in so many words |
| (c) no A2A inside one app; A2A only across a boundary | ✓ with a concrete example |

## Part 3 — my capstone (single-agent path)

**1. Most exposed failure: cascade.** An invalid intermediate result flows into the next tool call and ends as a
wrongly supported answer. Example: get_passage_context receives a chunk id that search_documents never returned, and
the agent then cites that passage as evidence.

```mermaid
flowchart LR
    A[search_documents] --> B[Unverified chunk ID]
    B --> C[get_passage_context]
    C --> D[Misleading citation]
    D --> E[Incorrectly supported answer]
    style B fill:#ffcdd2,color:#000
    style D fill:#ffcdd2,color:#000
    style E fill:#ffcdd2,color:#000
```

**2. Defense: validate the output with a provenance check**, run just before get_passage_context executes:
- the chunk id must have been returned by an ok search_documents or get_passage_context call in this run;
- if it can't be verified, the call is blocked;
- unsupported citations are removed from the final answer.

It is built in [`src/agents/coordination.py`](../src/agents/coordination.py) and shown in drill C1
([`docs/wk21-failure-runs/C1.json`](wk21-failure-runs/C1.json)).

**3. Conflict-resolution rule: the curated governance documents take precedence over web results.**

| Conflict | Rule |
|---|---|
| search_documents and search_web disagree | answer from the curated document, cite it, and say the web disagrees |
| the documents don't have enough information | use web search to fill the gap where appropriate |
| two authoritative documents contradict each other | say so, and escalate for human review |

**Grade: Strong.** The exposure is specific (the key's own single-agent example: tool A's bad output feeds tool B).
The defense is named and placed at a tool boundary (before get_passage_context executes), and it is tested. The
conflict rule is explicit and written as a priority rule.

One note: the first two rows match ADR 0001 §28 (R1, and the router prompt's "the web only fills gaps"). The third
row, two documents contradicting each other → escalate, is **not** implemented: no code detects it, and
escalate_to_human's reasons don't cover it. It is a candidate for W22, not a current rule.

## Overall

**Strong**, by a small margin. Part 1 is 5.5/6 (row 4's defense), Part 2 is full marks, and Part 3 is Strong. The
key's Strong band asks for 6/6 on Part 1, so the half point on row 4 is the only thing between this and a clean
Strong.

What to carry forward: **reducer or namespace when every contribution must survive; a lock or lease when only one
value may win.** Row 4 and Part 2b look alike and need different primitives for that reason.
