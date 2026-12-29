# KPI snapshot — Week 21 (coordination + communication, single-agent path)

**What changed:** coordination defenses on the tool chain (ADR 0001 §28). There is no new tool, no new model and
no change to the default path (graph runtime, base tools).
- the provenance check;
- the repeat-call breaker;
- the graceful step limit;
- the approval lease;
- the escalation write lock;
- the corpus-wins conflict rule.

**What was measured live:** the 20-question KPI-5 set through `/agent`, twice:
- `w21-graph-kpi5`: base tools, the same configuration as M3's `m3-graph-kpi5`;
- `w21-graph-kpi5-better`: the seven W20 tools.

Spend **$0.024** (approved ~$0.02: $0.0089 + $0.0149). The failure injections ran offline at $0
([wk21-failure-runs/](../wk21-failure-runs/README.md)).

**The lab's rule, checked:** *coordination failures should not appear in normal runs, and the defenses should not
fire on them.* On 40 live runs, the W21 checks blocked **0** calls (no false positives), and every tool step ran
(21/21 and 27/27).

## The 8 KPIs: W21 vs W20

| # | KPI | W20 (`docs/kpi/wk20-snapshot.md`) | W21 | Commentary |
|---|---|---|---|---|
| 1 | Task success rate | `/ask` 0.40 · agent base 0.30–0.35, better 0.25–0.35 (golden) | **carried** | The golden set was not re-run (not budgeted). The W21 checks change a run only when it repeats an identical call or reads a never-searched id, and that happened 0 times on the KPI-5 set. Not verified on the golden set: its W20 rows don't store tool arguments |
| 2 | Grounded response rate | `/ask` 0.66–0.69 · agent 0.46–0.60 | **carried** | as KPI 1 |
| 3 | Hallucination rate | `/ask` 0.31–0.34 | **carried** | The provenance check removes one route to an unsupported citation (drill C1). It did not fire live, so there is no measurable change |
| 4 | Retrieval hit rate | `/ask` 0.83 page hit@3 · agent context precision base 0.27–0.32, better 0.33–0.37 | **carried** | unchanged code path |
| 5 | Tool success rate | execution 1.000; selection not re-run with seven tools | **selection 1.00 (20/20) with both base and seven tools** · execution 21/21 and 27/27 | First selection check with all seven tools: W20 listed it as a prerequisite for any default change. The two new tools did not confuse routing on this set |
| 6 | Cost / query (KPI-5 set) | M3 `/agent` $0.00044 | **base $0.00044 · better $0.00074** | Base is unchanged. Better costs 1.7× on this set (W20 golden: 1.6×) |
| 7 | Latency p50 / p95 (KPI-5 set) | M3 `/agent` 2.90 / 6.05 s | **base 2.75 / 7.50 s · better 3.01 / 7.69 s** | p50 within noise. p95 is the slowest of 20 questions (one run), so +1.5 s is one slow question, not a trend. The checks are microseconds of string matching |
| 8 | Escalation rate | 0/20 golden (escalate_to_human never called) · 0/20 approvals (KPI-5) | **0/20 approvals · 0/20 escalations** | unchanged |

## W21-specific measures

| Measure | Result | Where |
|---|---|---|
| Coordination blocks on benign live runs (all false positives) | **0** base · **0** better | `docs/eval/runs/w21-graph-kpi5*.md` |
| Step-limit stops | base **0** · better **2** (doc_1, doc_4), both now with a partial answer | `w21-graph-kpi5-better` |
| Injected failures blocked or bounded | **5/5** (D1 hung tool, D2 undecided approval, C1 cascade, L1 loop, P2 escalation race) | `docs/wk21-failure-runs/` |
| Offline tests | **542** (W20: 518; W21 adds 23 in `tests/test_coordination.py` and 1 in `tests/test_hitl.py`) | `pytest tests` |

## What the live runs showed

- **The near-repeat loop is real, and the breaker doesn't catch it, by design.**
  - doc_1, the FEAT question that also looped in W17: search, then context, then two more searches with
    *different* queries.
  - doc_4: three context reads on *different* chunk ids.

  No call was identical, so the repeat-call breaker correctly stayed quiet. The graceful step limit is what
  helped: both runs now end with the last result as a partial answer, where W20 ended with "couldn't reach a
  final answer".
- **The provenance check had nothing to block live.** Every chunk id the model passed to get_passage_context came
  from that run's own results (4 context calls, all in doc_1 and doc_4; re-checked offline against the
  stored traces: 0 would be blocked). The check guards against invented or planted
  ids, which this benign set doesn't contain. Drill C1 shows what it stops.

## Next (W22 — M4, multi-agent debugging lab)

1. Use `docs/wk21-defenses.md` as the review map. Add cross-run tracing for the near-repeat loops (doc_1, doc_4,
   g014, g017) to see what the model was looking for.
2. Decide whether a "same topic" loop detector is worth measuring. It needs a similarity threshold and its own
   false-positive check.
3. Carry over from W20: retrieval first (DR #2's staged plan); the confidence route in code.
