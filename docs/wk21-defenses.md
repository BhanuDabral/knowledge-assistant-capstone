# W21 — the defense map: failure mode → defense → tested where

One page for W22 review (the M4 debugging lab). Rows are grouped by the week that added the defense. **Tested
where** names the offline test (always run by `pytest tests`), the drill or gauntlet scenario, and, where one
exists, the live run that confirmed it on real traffic.

The capstone is one agent (ADR 0001 §26), so the "agents" in the W21 failure modes are **tools in one chain** and
**requests in one API**.

## W21 — coordination failures (this week)

| Failure mode | Where it shows up here | Defense | Code | Tested where |
|---|---|---|---|---|
| **Cascade** | get_passage_context reads a chunk id no search returned in this run (invented, or planted by a web page); the cited-id guard then accepts it | **Provenance check**: the id must come from an ok search_documents / get_passage_context step of this run; otherwise the step is blocked and its citation is dropped | `coordination.provenance` | `test_coordination.py` group 1 (5 tests) · drill **C1** · live: 0 false positives in 20 KPI-5 runs with seven tools (`w21-graph-kpi5-better`) |
| **Circular loop** (identical) | the router asks for the same call again | **Repeat-call breaker**: an identical tool + arguments call is not run; the model is told to answer | `coordination.repeat_call` | `test_coordination.py` group 2 · `test_hitl.py::test_w21_an_identical_resend_after_a_rejection_never_reaches_the_gate` · drill **L1** · live: 0 false positives (both KPI-5 runs) |
| **Circular loop** (near-repeats) | different queries or chunk ids that circle the same topic (live: doc_1, doc_4 with better tools; W20: g014, g017) | **Graceful step limit**: the 4-step budget now answers from the last usable result instead of an empty-handed message | `coordination.partial_answer` in `graph._step_limit`, `Agent.run` | `test_graph.py::test_g1_…` · `test_coordination.py::test_a_router_that_never_stops_…` · drill **L1** · live: 2/20 stops in `w21-graph-kpi5-better`, both with partial answers |
| **Deadlock** (unbounded wait on a person) | a run paused for approval that nobody decides | **Approval lease** (15 min): expiry = auto-reject + `expired` audit row + freed checkpoint; a late Approve → 410 | `coordination.ApprovalLease`, `graph.expire_stale` | `test_coordination.py` group 3 (8 tests) · drill **D2** |
| **Deadlock** (a hung tool) | a Qdrant or web call that never returns | **Per-attempt timeout + abort** (M3, already there): 20 s per attempt, retries, breaker | `defenses.run_with_timeout` | `test_defenses.py::test_breaker_opens_after_repeated_timeouts_and_short_circuits` · `test_gauntlet.py::test_a_search_timeout_is_retried_and_recovers` · drill **D1** |
| **Race** on a shared row | two requests escalate the same question at once | **SQLite write lock** (`BEGIN IMMEDIATE`) around check + insert | `EscalationLog.open_ticket` | `test_coordination.py` group 4 (3 tests) · drill **P2** |
| **Double decision** | two Approve clicks on one paused run | **Lock** (W17): one atomic pop; the second click gets 404 | `graph.resume_events` | `test_hitl.py::test_two_clicks_on_approve_cannot_send_twice` |
| **Silent conflict** between sources | a web result disagrees with a corpus passage | **Explicit rule**: corpus wins; say that a web source differs (prompt, ADR §28) | `router.SYSTEM_PROMPT` | `test_coordination.py::test_the_conflict_rule_is_in_the_system_prompt` (wording only: no live conflicting case yet) |

## W14 — tool failures (ADR 0005)

| Failure mode | Defense | Tested where |
|---|---|---|
| Transient (429, timeout, 5xx) | retry with backoff, idempotent tools only | `test_defenses.py::test_retry_succeeds_after_two_429s` · gauntlet S1 |
| Permanent (bad arguments, unknown tool) | fast-fail, degrade, no retry | `test_graph.py::test_g2_…` · `test_defenses.py::test_p1_…` · gauntlet S2 |
| Silent (an empty or wrong result) | cited-id guard; reflection retries an empty result once (W17) | `test_planning.py::test_reflection_retries_at_most_once_per_run` · gauntlet S3 |
| Cascading (a service down) | circuit breaker on search_documents / search_web | `test_defenses.py::test_breaker_opens_after_repeated_timeouts_and_short_circuits` · gauntlet S4 |
| Adversarial (an injected instruction to write or delete) | SQL rails (SELECT only, one table) + permissioning: side-effecting tools need a person (W17 gate) | `test_agents.py::test_select_allowed_write_denied_and_both_audited` · `test_defenses.py::test_permissioning_blocks_…` · `test_hitl.py::test_a_side_effecting_call_pauses_…` · gauntlet S5 |
| Runaway loop | 4-step budget (W21: graceful) | `test_graph.py::test_g1_…` · gauntlet S6 |

## W16–W17 — graph guardrails

| Failure mode | Defense | Tested where |
|---|---|---|
| Cost runaway | $0.002 cost cap, checked before every model call, with a partial answer | `test_graph.py::test_cost_limit_routes_to_degradation` · `test_cost_limit_with_nothing_gathered_says_so` |
| Personal data in the question | PII scrub before any model call | `test_graph.py::test_pii_check_blocks_pii` · `docs/wk8-pii-audit.md` |
| Bad plan text | plan validated, advisory only | `test_planning.py` |

## W18 — prompt injection (ADR 0001 §25, [wk18-defenses.md](wk18-defenses.md))

| Failure mode | Defense | Tested where |
|---|---|---|
| Instructions inside passages or web pages | separation markers + quarantine | `test_injection_defence.py::test_quarantine_…` · red-team 5/5 live (M3) |
| Off-list or malformed send | allow-list + schema check, before the approval gate | `test_injection_defence.py` · `scripts/injection_tests.py` |
| Exfiltration or prompt leak | output filter on arguments and the final answer | `test_injection_defence.py` |

## What is not defended (known limits, ADR 0001 §28)

- **Near-repeat loops** are bounded (4 steps) and answered gracefully, but not detected earlier. A "same topic"
  detector would need a similarity threshold, and that needs measuring first.
- **Leases and paused runs live in memory.** An API restart loses them.
- **One API process.** With several workers, the lease and the W17 lock would have to move into a shared store.
- **The corpus-wins rule is a prompt instruction**, not code. No question in our sets produces a real conflict
  yet, so it is untested live.
