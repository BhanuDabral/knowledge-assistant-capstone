# W22 activity — the debugging drill

I answered before the answer key was opened, and grading against the key came afterwards. Part 3 and the comparison
table in Part 2(c) use this week's recorded results, so they are not blind estimates.

## Part 1 — read a trace and localise the failure

**(a) Which step is the origin? Step 1, the research agent's search tool.** It is the first step with an empty output,
and the later steps fail because of it.

| Step | Agent | Action | Output | Diagnosis |
|---|---|---|---|---|
| 0 | Supervisor | Plan | research then write | successful |
| 1 | Research | Search | empty | **failure origin** |
| 2 | Writer | Draft | empty | cascading failure |
| 3 | Supervisor | Finalise | empty | final symptom |

The trace shows where the failure started. Finding out why the search returned nothing needs further investigation.

**(b) Why is the writer not the bug?** It received empty research results, so it had no evidence to build a grounded
answer from. This is a cascade (W21): the writer's empty output is a downstream symptom, although the writer should also
have rejected the invalid input.

**(c) What makes it reproducible every time? Record → replay.** Record the model decisions, tool arguments, tool
responses and execution state of the failing run, and replay those values with no new API or model calls. The same path
and the same failure then happen every time.

**Score: 3/3.**

| Key's criterion | My answer |
|---|---|
| Origin = step 1, the first empty tool output | ✓ |
| The writer is downstream, not the cause | ✓ |
| Record and replay | ✓ with one correction: replay the **decisions** and let the tools run for real. The bug here is in the search. If its empty response is replayed too, the run stays broken even after the search is fixed |

## Part 2 — choose the fix and reason about cost

**(a) Validate the output, at the boundary between the research agent and the writer.** Check that the research output is
non-empty, structurally valid and usable before passing it on. Retries must be bounded.

```mermaid
flowchart TD
    A[Research agent] --> B[Search tool]
    B --> C{Valid and non-empty?}
    C -->|Yes| D[Writer agent]
    C -->|No| E[Retry with a revised query]
    E --> F{Valid?}
    F -->|Yes| D
    F -->|No| G[Graceful fallback or escalation]
    D --> H[Final answer]
```

**(b) 48 model calls, 40 of them research/search (83%): circular delegation, or a runaway research loop.** The supervisor
may keep sending the same request to the research agent without progress. The call counts suggest it; the trace would
confirm it.

| Remediation | Purpose | Priority |
|---|---|---|
| **Tool budget** | limit the searches per request | primary |
| Max-iteration guard | limit the total number of iterations | secondary |
| Plan-length cap | stop overlong plans at the start | preventive |

For example, at most three searches per request. After that, answer from the evidence available or return a graceful
fallback.

**(c) Exact text cannot be the regression test**, because a model can word the same correct answer differently, even at
temperature 0. Compare structure and semantic correctness instead: tools selected, their order, valid arguments, usable
outputs, a correct and grounded answer, no guardrail violations, and cost and latency within budget.

| Two live runs of the same 20 questions | M3 and W21 | W21 and W22 |
|---|---|---|
| Same tools in the same order | 20/20 | 20/20 |
| Identical answer text | 13/20 | 12/20 |

An exact-text test would flag eight W22 answers as changed although the tool sequence is the same. Whether they are
correct has to be judged separately.

**Score: full marks.**

| Key's criterion | My answer |
|---|---|
| (a) validate at the research → writer boundary | ✓ plus a bounded retry and a fallback |
| (b) a runaway-loop mode **and** a matching cap | ✓ both |
| (c) non-deterministic text; compare structure | ✓ plus semantic correctness, which goes beyond the key. Corrected above: I had labelled both columns "against M3". The 12/20 compares W22 with **W21**; against M3 it is 10/20 |

## Part 3 — my capstone (single agent with tools)

**(a) The failure: a wrong retrieval filter that cascades.** Question: "What must a bank do under FSM-N05?" A wrong
`min_year=2099` filter keeps the relevant documents from being found.

| Step | Tool | Result | Diagnosis |
|---|---|---|---|
| 1 | `search_documents` | 0 passages | failure origin |
| 2 | `get_passage_context` | blocked | provenance check |
| 3 | `get_passage_context` | blocked | provenance check |
| 4 | `get_passage_context` | blocked | provenance check; the step budget is then used up |

Step 1 reports `status = ok` although it returned nothing. That makes it a silent failure: the tool ran, but delivered no
evidence.

| Stage | On my capstone |
|---|---|
| 1. Reproduce | replay the recorded FSM-N05 run with the wrong `min_year=2099` filter |
| 2. Trace | read each step's arguments, status, passage count and chunk ids, and find the first bad result |
| 3. Isolate | compare the failing search with the original one, and test the year filter on its own |
| 4. Fix | validate the date filter, detect an empty result, retry once with corrected parameters, keep the provenance check |
| 5. Verify | replay the corrected run, check the passages and citations, run the regression suite |

The original trace ([`doc_4.jsonl`](wk22-debug-runs/doc_4.jsonl)) returned five passages at step 1, against zero in the
injected one ([`doc_4-injected.jsonl`](wk22-debug-runs/doc_4-injected.jsonl)). The provenance check already exists. The
filter validation is my recommended improvement.

**(b) Load and cost**, from [`wk22-load-test.md`](wk22-load-test.md):

| Users | p95 | Errors | Test |
|---|---|---|---|
| 5 · 10 · 20 · 50 | 3.8 · 3.1 · 3.4 · 3.5 s | 0% | live |
| 100 · 200 · 400 | 4.6 · 4.8 · 8.5 s | 0% | simulated |
| 800 | 19.0 s | 0.1% | simulated |

I expect one API process to reach its limit at about **200 users**. Live tests confirm 50; 200 is an estimate.

| Endpoint | Per request | Per 10,000 requests |
|---|---|---|
| `/ask` | $0.1212 / 907 = $0.000134 | **$1.34** |
| `/agent` | $0.00044 | $4.40 |

Model cost only, for the measured questions, without hosting.

**Grade: Strong.** The failure is specific, the five steps are concrete, and measured and estimated numbers are kept apart.

| Checked against the repo | |
|---|---|
| Trace, load and cost figures | ✓ all match |
| Steps 3 and 4 | corrected above: I had called step 3 a "repeated invalid request". Each step asked for a **different** passage, so the repeat-call check never fired. The provenance check blocked all three |
| "The original successful trace" | reworded above: its searches worked, but the run used all 4 steps and never gave a final answer |
| The filter fix | a real gap: the tool accepts any year from 2000 to 2100, so 2099 passes. **Not built**: a candidate, not a current defense |
| Verify by replay | needs one more step: a replay repeats the old decisions, so after the fix also make one new live run |

## Overall

**Strong.** Part 1 is 3/3, Part 2 is full marks and Part 3 is Strong.

What to carry forward: **replay the decisions, not the tool results**, and **`status = ok` is not the same as a useful
result**.
