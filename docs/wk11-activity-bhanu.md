# W11 activity — Diagnose Sam's eval report

> Drafted by Claude Code for the W11 activity — review and reword in your own voice before the pairing session.

**Verdict in one line:** the report is not "all green". It shows two real defects (retrieval and stale cache), one
generation weakness, and a measurement process that makes every number in it unreliable.

## 1. Diagnosis

| # | Symptom (which number) | Layer | Most likely cause | Evidence I'd pull to confirm |
|---|---|---|---|---|
| 1 | Context precision 0.44; g004/g008/g011 each carry 2 off-topic chunks in the top 3 | **Retrieval** | Ranking got noisier: the re-ingest changed chunking, or hybrid/rerank weights drifted (W9) | Per-row retrieved chunk ids before vs after the re-ingest; chunk-size distribution of the 3 re-ingested docs; the retrieval config in the run |
| 2 | Context recall 0.58; g015 answers the remote-work half only (recall 0.33) | **Retrieval (coverage)** | Multi-hop: the second document's chunk never reaches the top-K | Rank of the meetings-policy chunk at k = 10 for g015; recall on the `harder` rows only |
| 3 | Faithfulness 0.61; g019 invents a "5% crypto match" (0.20) | **Generation** | The prompt doesn't make "answer only from the context, otherwise say you don't know" binding; the edge rows prove it | g019/g020 answers + the prompt version used; whether the retrieved context for g019 was empty or off-topic (if off-topic, retrieval feeds the hallucination) |
| 4 | Cache hit rate 12 % (and repeated questions that hit last week now miss); cost $0.0004/query and p50 690 ms both up | **Cache (volume)** | The mid-run re-ingest cleared the cache (correct) and nothing re-warmed it, so most queries paid the full pipeline | Cache entry count and oldest `created_ts` vs the re-ingest time; the changelog row for the update |
| 5 | Cache-hit accuracy 0.70 **below** cache-miss accuracy 0.83 | **Cache (correctness)** | Some surviving entries answer from the OLD versions of the re-ingested docs: stale hits (W10 incident pattern) | The hits whose questions touch the 3 updated docs; replay them with the cache bypassed and compare answers |
| 6 | Rows tagged `v2.w10` **and** `v3.w11` in one run | **Process** | Re-ingesting halfway through means the aggregate averages two different KBs; no number in it describes either | `SELECT kb_version, COUNT(*) … GROUP BY kb_version` for the run |
| 7 | Tool success 0.00, escalation 0.00 | **Reporting** | Neither capability exists yet (W13 / W17). 0.00 reads as "always fails / never escalates": a fabricated number | The KPI definitions: both must read `N/A (W13 …)` / `N/A (W17 …)` |
| 8 | Every threshold 0.30, "all passed" | **Reporting** | Tutorial floor values: a suite that can't fail tests nothing | Any metric could drop by half and still pass: e.g. precision 0.44 → 0.31 |
| 9 | "Hallucination rate 0.39" | **Reporting** | 1 − faithfulness is the unsupported-*claim* density, not the share of hallucinating answers (which is higher) | Count answers with ≥ 1 unsupported claim; label KPI #3 as the proxy it is |

## 2. Prescriptions

1. **Retrieval:** compare the 3 re-ingested docs' chunking with the rest; restore the W9 config that was measured; re-check precision on g004/g008/g011.
2. **Retrieval:** for multi-hop questions retrieve deeper (k = 5–10) or decompose the question; re-measure recall on the `harder` rows.
3. **Generation:** make the "only from the passages; if they don't contain it, say so and name the document to check" instruction explicit and test it on g019/g020 before anything else in the prompt changes.
4. **Cache volume:** accept the cold cost after an update, or re-warm with reviewed questions; report the hit rate *after* warming, not during.
5. **Cache correctness:** clear the cache on every document update (default, never optional), and evaluate with the cache bypassed so stale hits can't flatter or hurt the scores.
6. **Process:** freeze the KB for the whole run and re-run all 20 against one `kb_version`; refuse mixed runs in code (the capstone's `compute_kpis` raises on them).
7. **Reporting:** show tool success and escalation as N/A with the week they arrive.
8. **Reporting:** set thresholds from a baseline (§3) and record the rule and numbers in the ADR.
9. **Reporting:** call KPI #3 "unsupported-claim density (1 − faithfulness)", or measure the answer-level rate.

## 3. Thresholds Sam should use

**Rule:** run the live baseline at least twice on a frozen KB; for each metric, bar = lowest run − max(run-to-run
spread, 0.03), rounded down. A real regression trips it; judge noise doesn't. Record bar, runs, judge model and
RAGAS version in the ADR, and re-baseline whenever any of them changes.

Sam has no clean baseline (mixed KB), so any digits now are placeholders. Applying the rule to Sam's own numbers
*after* a clean re-run would give bars a few points under the new aggregates, not 0.30. For reference, my
capstone's baseline produced the bars in `eval/thresholds.json` this way.

## 4. My DR #2 statement for Sam

"It's not ready for M2. Two defects first: **retrieval**, because precision 0.44 and recall 0.58 mean the model is
often answering from the wrong or incomplete passages, which also drags faithfulness down, so fixing it may lift
two metrics at once; and **stale cache answers**, because a cache hit that is less accurate than a miss is a
correctness risk to every user who repeats a question. The 'all green' result doesn't stand: the run mixes two KB
versions, two KPIs are invented zeros, and the thresholds sit on the floor. I'll re-run all 20 against one frozen
KB with the cache bypassed, report tool and escalation as N/A, set thresholds from that baseline, and come back
with numbers I can defend."
