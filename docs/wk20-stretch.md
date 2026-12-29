# W20 stretch — the other path, briefly: a 2-worker sketch

The lab's Step 5 (optional): on the single-agent path, sketch a 2-worker version. This is a sketch on paper plus a
$0 count on the W20 traces. Nothing was built: the W19 decision (ADR 0001 §26) still holds.

## The design: a supervisor and two worker subgraphs

The partition follows the W20 Notebook 1 rule: one owner per tool, every needed tool owned. With the two W20 tools
it covers all seven tools (W20 Notebook 1, Exercise 3: role bleed none, coverage gap none).

| Worker (subgraph) | Owns | Does NOT do | Hands back |
|---|---|---|---|
| **retrieval** | `search_documents`, `get_passage_context`, `search_web` | counts, arithmetic, sends, tickets | cited passages or web results (untrusted) |
| **actions** | `query_sql`, `calculate`, `send_answer_email`, `escalate_to_human` | read passage text | rows, a number, an outbox id, a ticket id |
| **supervisor** | route + aggregate | do a worker's work | the cited answer |

```
START → supervisor ─┬─→ retrieval (subgraph: think → tool → reflect loop) ─┐
                    └─→ actions   (subgraph: think → approval → tool loop) ─┴→ supervisor → finish → END
```

Built the W20 Notebook 2 way, each worker would be its own `StateGraph`, compiled and added to the supervisor
as a node. Two things would move:
- the approval gate would sit inside the actions subgraph;
- the W18 separation layer would become structural: passages from retrieval never reach the worker that can send
  email (dual-LLM isolation).

## The count on the W20 traces ($0)

The W19 model (`scripts/multiagent_compare.py`):
- the supervisor costs 1 call to decompose and 1 to synthesise;
- each active worker costs 1 plan call (0 when lean) + its tool calls + 1 to return;
- the single agent costs 1 router call per tool call + 1 for the answer (+ 1 if it planned).

| Run (20 golden questions) | Single agent, calls / q | 2-worker, calls / q | Multiplier | Hand-offs / q | Questions that need both workers |
|---|---|---|---|---|---|
| `wk20-agent-base-1` | 2.20 | 5.20 (lean 4.20) | 1.9–2.4× | 3.00 | 0 / 20 |
| `wk20-agent-base-2` | 2.20 | 5.20 (lean 4.20) | 1.9–2.4× | 3.00 | 0 / 20 |
| `wk20-better-tools-1` | 2.65 | 5.65 (lean 4.65) | 1.8–2.1× | 3.00 | 0 / 20 |
| `wk20-better-tools-2` | 2.50 | 5.50 (lean 4.50) | 1.8–2.2× | 3.00 | 0 / 20 |

The formula counts an answer call for every question. In both better-tools runs, g014 and g017 stopped at the
4-step budget, so no answer call was made. Their single-agent figure is therefore 0.10 calls per question too
high, which flatters the split slightly.

## What the sketch shows

- **No golden question needs both workers.** Every question used retrieval only (search_documents, with or
  without get_passage_context) or the web. A split would add a supervisor round trip to every question and
  route to one worker every time.
- **The multiplier is the W19 number again,** 1.8–2.4×. The extra context calls make the single agent a little
  dearer, which narrows the ratio a little. It never reaches break-even.
- **What the split would buy is isolation by construction.** The W18 layers already stop the measured attacks
  (live red-team 5/5), so this stays a revisit trigger in ADR 0001 §26, not a reason to build.
- **Where the W20 tools would sit is a role-design question, settled here:**
  - get_passage_context reads corpus text, so it belongs with retrieval;
  - escalate_to_human reaches a person, so it belongs with actions, next to the email tool;
  - putting either tool in both workers would be role bleed, the failure W20 Notebook 1 warns about.

The single-agent path stays. W20's numbers are in [docs/kpi/wk20-snapshot.md](kpi/wk20-snapshot.md), and the
decision is in ADR 0001 §27.
