# W12 — Debugging my own system: g011 (the lowest-scoring golden question)

> Drafted by Claude Code from the W12 runs — review and reword. Workflow: `docs/runbooks/rag_debugging.md`;
> buckets: `docs/debugging/rag_failure_taxonomy.md`. Traces: `docs/debugging/g011-trace-k3.txt`, `g011-trace-k5.txt`.

**Why g011.** Ranked on the two W11 live runs (18 answerable questions, judge accuracy then the four RAGAS scores),
g011 is the worst: judge accuracy 1 in both runs (task success 0/2), context precision 0.00, context recall 0.00,
faithfulness 0.30.

> **g011:** *What two measurable indicators are recommended in the Agentic AI Framework to audit human oversight
> effectiveness and signal rubber-stamping or review fatigue?*
> **Ideal:** (1) the human override rate (a low rate may signal rubber-stamping); (2) human response time when
> reviewing agent actions (a shorter time may signal automation bias or review fatigue). Source: MGF for Agentic AI, p.30.

## 1. Reproduce
`python scripts/trace_query.py --golden g011`: the same top 3 every run (retrieval is deterministic); the answer is
wrong every time, in different words ("defining significant checkpoints … regularly auditing human oversight";
"the regular auditing of approvals and monitoring for alert fatigue"). Not flaky, so not infra.

## 2. Narrow (the trace)
```
[2]   CACHE        bypassed (use_cache=False, as in eval runs)
[3]   RETRIEVE     top-3 by dense · page hit@3: YES (1/3 relevant)
        chunk_ids: [… :p29:c177, … :p29:c176, … :p3:c16]   relevant: [true, false, false]
[5]   PROMPT       prompt built (529 tokens) · has_grounding_instruction: true
[6]   GENERATE     cited: [… :p29:c177, …] · confidence 0.95
ANSWER: … two measurable indicators …: defining significant checkpoints that require human approval and
        regularly auditing human oversight …
```

## 3. Isolate: the first wrong stage is RETRIEVE
- Cache: bypassed. Prompt: grounding instruction present, prompt v2. Neither is the cause.
- Retrieve *looks* fine by the KPI: **page hit@3 = YES**, because chunk c177 spans pages 29–30.
- But the chunk text says otherwise. c177 ends with the list's lead-in: *"… Regularly auditing the effectiveness of
  human oversight."* The list itself, *"Tracking measurable indicators ▪ Human override rate … ▪ Human response
  times …"*, is chunk **c178, ranked 4th** (score 0.661), one place outside k = 3.
- **Bucket: retrieval, a recall miss** caused by a list split from its lead-in across two chunks (the W9 failure
  analysis already named "lists split across chunks"). Generation then did the worst thing with thin evidence: it
  turned the lead-in into "two indicators" instead of saying the passages don't list them; that is a second,
  smaller problem, downstream.
- **An evaluation finding too:** the page-level hit counts g011 as a hit while the answer text never reached the
  model. KPI #4 at page level over-states retrieval for split content (ADR 0001 §18).

## 4. Fix: the smallest change, one thing
Candidates: (a) k = 3 → 5 (one setting, `PIPELINE_RAG_K`, no code); (b) neighbour-chunk expansion (code);
(c) re-chunk so lists stay with their lead-in (re-index the KB). (a) is the smallest.

On the failing question first: `python scripts/trace_query.py --golden g011 --k 5` → page hit@5: 2/5 relevant
(c178 now at position 4) and the answer is **correct**: *"1) Human override rate … a low rate may signal
rubber-stamping behaviours. 2) Human response times … a shorter time may signal automation bias or review
fatigue."* Prompt 640 → 838 tokens; cost $0.000157 → $0.000188 for this query.

**Adoption rule, written before the golden-set runs:** adopt k = 5 only if, over two live runs, (1) task success
(all 20) rises by ≥ 0.10 over W11's 0.40, (2) faithfulness, answer relevance and context recall stay above their
W11 bars, and (3) cost per query rises < 50 %. Context precision is expected to fall (two more chunks in its
denominator): a definition change, which means re-baselining the bars if adopted.

## 5. Verify: the whole golden set (two live runs at k = 5 vs the two W11 runs at k = 3)

| | W11 k = 3 (run 1 / 2) | **k = 5** (run 1 / 2) | Rule |
|---|---|---|---|
| Task success, all 20 | 0.40 / 0.40 | 0.45 / 0.50 (mean **+0.075**) | needs ≥ +0.10 → **not met** |
| Faithfulness (18 answerable) | 0.717 / 0.739 | 0.795 / 0.804 | ≥ 0.68 ✓ |
| Answer relevance | 0.806 / 0.843 | 0.924 / 0.879 | ≥ 0.76 ✓ |
| Context precision | 0.440 / 0.440 | 0.460 / 0.486 | (expected to fall; rose) |
| Context recall | 0.484 / 0.456 | **0.614 / 0.697** | ≥ 0.42 ✓ (+0.19 vs noise 0.03) |
| Cost / query | $0.00017 | $0.000211 (+24 %) | < +50 % ✓ |
| Latency p50 | 3.08 / 2.75 s | 3.19 / 2.77 s | |

Per question (task success, both runs): **fixed g011** (accuracy 1 → 4) and **g006** (2 → 4), both because recall went
0 → 1.0; **broke g001**, the FEAT question (4 → 2 in both runs). At k = 5 the two extra chunks (pp. 6 and 12) carry
FEAT *sub-principle* headings, and the model now lists "Justifiability" or "Accuracy and Bias" among the four. At
k = 3 it had answered correctly from memory (W11 hand check: correct but ungrounded). The same failure as W9's
hybrid retrieval.

**Decision: keep k = 3.** The rule written before measuring is not met (+0.075 < +0.10), and the one regression is the
question this project was built around. k = 5 stays a measured candidate: it is the strongest recall lever found so
far, and its cost (+24 %) is affordable.

**Root causes behind the three flips (different ones):**
- **g011: a list split from its lead-in across two chunks** (c177 / c178): a chunking problem; a deeper k reaches the
  second chunk.
- **g001: ranking.** Two chunks do name all four principles together (the title chunk, p.1 c0, and p.3 c7), but
  neither reaches the top 5; what a deeper k adds are sub-principle chunks (pp. 6, 12), which pull the answer off.
- **g006:** recall went 0 → 1.0 at k = 5; not traced yet.

So a deeper k helps chunking misses and can hurt where the right chunk is outranked by look-alikes. Next to test:
keep lists with their lead-in at ingestion (or add the neighbour chunk), and query-side fixes for g001-type ranking;
then re-run both k values. Recorded in ADR 0001 §18 and the DR #2 one-pager as the open trade-off.

Cost of this verification: ≈ $1.5 (two runs, RAGAS gpt-4o ≈ $0.66 each with 5 passages, judge ≈ $0.07 each).
