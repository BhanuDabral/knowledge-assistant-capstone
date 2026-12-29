# KPI Snapshot — Week 20 — one agent with better tools (single-agent path)

> W20 Track B (ADR 0001 §26 → §27): two new tools in `src/agents/better_tools.py`.
> - `get_passage_context`: reads the chunks around a passage.
> - `escalate_to_human`: opens a review ticket, automatically, with an audit log.
>
> Both sit behind `PIPELINE_AGENT_TOOLS=better`. For the first time, the agent was run on the 20-question golden set
> (graph runtime, gpt-4o-mini, `capstone_chunks_v2`), two runs per path. Rows are in `data/answers.db`
> `eval_results` with the new `path` column.
>
> The `/ask` path is unchanged since W12, so its KPIs carry over.
>
> Rules were written before the runs: [wk20-rules.md](wk20-rules.md). The paired comparison is in
> [wk20-paths-compare.md](../eval/runs/wk20-paths-compare.md).

## Result in one line

**The better tools did not improve answer quality, and they cost 1.6× as much. By the rules written beforehand
(B1 and B4 fail), the default stays `base`; the tools ship behind the flag.** The bigger finding is about the
agent itself: on the golden set, the M3 agent answers worse than `/ask` (task success 0.30–0.35 against 0.40).

## The rules (written before the live runs)

| # | Rule | Result | Pass |
|---|---|---|---|
| B1 | judge accuracy +0.25, or task success +2 questions (18 answerable, mean of 2 runs); paired regressions ≤ 1 | accuracy **−0.00** (1.97 → 1.97) · task success **−0.5** questions (4.5 → 4.0 of 18) · 0 fixed, 0 broken | ✗ |
| B2 | ≤ 1 escalation on the 18 answerable, in each better-tools run | 0, 0 | ✓ |
| B3 | faithfulness on answered rows: better ≥ base − 0.05 | 0.604 → 0.624 (+0.020) | ✓ |
| B4 | cost and p95 latency: better ≤ 1.5 × base | cost $0.000607 → $0.000969 (**×1.60**) · p95 8.5 → 9.5 s (×1.11) | ✗ |
| B5 | tool execution success ≥ 0.95 and 0 blocked, each run | 1.000, 1.000 · 0, 0 | ✓ |

**Decision (fixed in the rules):** B4 failed, so the default stays `base`. A fix and a re-run would be a new
decision with a new budget. Because B1 also failed, there is nothing to fix *toward* yet: the tools did not move
quality.

## The 8-KPI dashboard: W20 vs M3 (wk18)

The golden set is a different question set from the KPI-5 set that M3 used for KPIs 5–8. So the W20 agent columns
are a new baseline, not a trend point. "Base" is the M3 agent (five tools); "better" adds the two W20 tools. Ranges
are the two runs of each path.

| # | KPI | M3 (wk18) | W20 `/ask` | W20 agent · base (golden) | W20 agent · better (golden) | Commentary |
|---|---|---|---|---|---|---|
| 1 | Task success rate (judge) | 0.40 (`/ask`) | **0.40** (carried) | **0.30–0.35** (6–7/20; 4–5/18 answerable) | **0.25–0.35** (5–7/20; 3–5/18) | The agent is below `/ask` on the golden set. Better tools: no change beyond noise |
| 2 | Grounded response rate (faithfulness, all 20) | 0.66–0.69 (`/ask`) | **0.66–0.69** | **0.51–0.60** | **0.46–0.47** | On answered rows only: base 0.54–0.67, better 0.62–0.63 (B3). The all-rows figure falls because the two step-limit stops score 0 |
| 3 | Hallucination rate (1 − faithfulness, a proxy) | 0.31–0.34 | **0.31–0.34** | 0.40–0.49 | 0.53–0.54 | moves with KPI 2 |
| 4 | Retrieval hit rate | 0.83 page hit@3 (`/ask`) | **0.83** | context precision 0.27–0.32 | context precision 0.33–0.37 | Not like-for-like with page hit@3. Better reads more passages, so precision rises a little; recall 0.33–0.37 → 0.36–0.39. Better's range includes g004, re-scored after a RAGAS timeout (below) |
| 5 | Tool success rate | 1.00 (20/20 selection, KPI-5 set) | — | **1.000** execution (24/24 steps per run) | **1.000** execution (33 and 30 steps) | Selection on the KPI-5 set was not re-run with seven tools (not budgeted) |
| 6 | Cost / query | `/agent` $0.00044 (KPI-5 set) · `/ask` $0.00017 | $0.00017 | **$0.00061** | **$0.00093–0.00101** | Golden questions are longer than KPI-5 ones. Each context call adds a router turn that re-sends the whole history with the new passages: about $0.0008 per call ((better-1 − base-1) × 20 / 10 calls) |
| 7 | Latency p50 / p95 | `/agent` 2.90 / 6.05 s | 2.75–3.08 / 3.3–3.5 s | **4.3–4.8 / 8.3–8.7 s** | **4.8–5.0 / 9.3–9.7 s** | +0.3 s p50, +1 s p95 |
| 8 | Escalation rate | 0/20 (approvals, KPI-5 set) | — | **0/20** | **0/20** (escalate_to_human never called) | B2's target was met trivially. The confidence route exists but gpt-4o-mini did not choose it (see below) |

**RAGAS timeout (fixed, then re-scored).** In both better-tools runs, g004's context precision came back empty. The
row carried 13 passages (search, then get_passage_context twice), and context precision makes one judge call per
passage. With 16 jobs running at once, that one job passed RAGAS's 180 s per-job default. KPI 4 for better was first
reported over 19 rows (0.34–0.39). `score_live` now passes `RunConfig(timeout=600)`, and `score --missing`
re-scores only the empty (row, metric) pairs. Run alone, g004 took 38–39 s and scored **0.0** in both runs (none of
its passages was relevant), so better's KPI 4 is 0.33–0.37 over all 20 rows. No rule uses context precision, and
the path comparison is unchanged.

## What the runs showed (hand spot-check of 7 questions)

- **The context tool works when it is used on the right passage.** g011 (two oversight indicators), better-1:
  search → context → acc 4, success. Better-2 did not call the tool on the same question and failed. The question
  is therefore "unstable", not "fixed".
- **The question it was built for never called it.** g003 (four Research-Exception conditions) answered from the
  first search in all four runs, listing 3 of 4. The model did not see the list as cut off.
- **On a retrieval miss, more context made answers worse.** g004 (four Agentic-AI dimensions): the base agent
  declined in both runs. With better tools, it read around the wrong passages and listed the wrong dimensions
  (groundedness 2). A decline turned into a confident wrong answer.
- **The FEAT-style loop moved to the context tool.** g014 and g017 reached the 4-step budget in both better runs,
  calling get_passage_context 2–3 times. g017 is the false-premise question: it asks for three elements where the
  source lists four.
- **Escalation never fired.** gpt-4o-mini declined in prose instead (5–6 declines per run). The out-of-scope edges,
  g019 and g020, went to search_web, which runs on offline fixtures here; the model then declined correctly
  (acc 4). The description's "only when … found nothing relevant after you searched" may be too strict for a model
  that always finds *something*.
- **Retrieval targeting is still the constraint.** This is the DR #2 finding again. 12 of 18 answerable questions
  fail on both paths. A tool that reads around a passage can only help once the right passage is found.

## Spend

| Step | Cost |
|---|---|
| dry run (2 rows, three steps) | $0.080 |
| agent answers (4 × 20) | $0.063 |
| RAGAS (4 runs) | $2.685 |
| W5 judge + refusal labels (4 runs) | $0.299 |
| **Total for the W20 runs** | **$3.13** (estimate $2.50; RAGAS cost $0.64–0.70 per run, not $0.50) |
| g004 context-precision re-score after the timeout fix (approved separately; 2 × 13 gpt-4o calls) | $0.081 |
| **Total including the re-score** | **$3.21** |

## Tests
518 offline tests (W19: 475; W20 adds 37 in `tests/test_better_tools.py` and 6 in `tests/test_ragas_rescore.py`). `pytest eval`: 27 passed, 1 skipped.
Both W20 notebooks run green as shipped (5 + 9 code cells, 0 tracebacks).

## Next (W21–22, single-agent path)
1. **Retrieval before tools (KPI 1).** Chunk-level answer labels for the golden set, then one retrieval cause at a
   time (DR #2's staged plan, not started). The W20 data shows a better reader cannot fix a wrong first search.
2. **If get_passage_context is kept:** make it cheaper and harder to loop. Options are one call per question,
   enforced in code rather than in the description, and neighbours appended to search_documents' own result for
   list-shaped questions. Then re-measure under new rules.
3. **The confidence route (KPI 8):** decide it in code (no passage above a score threshold → escalate) instead of
   leaving it to the model, with a target fixed before measuring.
4. **Re-run KPI 5 selection with seven tools** before any default change. More tools can confuse routing.
