# W22 — Failure taxonomy review #2: every failure defended, W14–W22

DR #4 review material. It sorts **every** failure mode the capstone has defended since W14 into the five W14
categories, and for each one names the defense and where it is tested. Review #1 was W14
([failure_oriented_design.md](failure_oriented_design.md)). The week-by-week view is
[wk21-defenses.md](wk21-defenses.md).

**How I sort:** by the *cause*, not the symptom. The category decides the defense, so a wrong category means a wrong
fix: retrying a permanent error wastes calls, and fast-failing a transient one gives up too early.

| Category | The question that decides it | Defense family |
|---|---|---|
| **Transient** | Would the same call work in a moment? | retry, timeout |
| **Permanent** | Would it fail the same way every time? | fail fast, validate |
| **Silent** | Did it "work" but give something wrong or missing, with no error? | check the output |
| **Cascading** | Did one part's problem become another part's problem? | contain it at the boundary |
| **Adversarial** | Did someone put it there on purpose? | least privilege, separation, a person |

Test names are in `tests/`. "Drill", "gauntlet" and "red-team" are repeatable scripts ($0).

## Transient — 4 failure modes

| Failure | Defense | Tested where | Week |
|---|---|---|---|
| Qdrant or OpenAI answers 429 or 5xx during a tool call | retry with backoff, idempotent tools only | `test_defenses::test_retry_succeeds_after_two_429s` · gauntlet S1 | W14 |
| A tool call hangs | 20 s limit per attempt, then retry, then answer without it | `test_gauntlet::test_a_search_timeout_is_retried_and_recovers` · drill D1 | M3, W21 |
| The metadata database is locked for a moment | classified transient, so retried | `test_gauntlet::test_a_locked_side_db_is_transient` | W14 |
| A non-idempotent call fails part-way | **not** retried, so it cannot run twice | `test_defenses::test_p4_a_non_idempotent_tool_is_not_retried` | W14 |

## Permanent — 5 failure modes

| Failure | Defense | Tested where | Week |
|---|---|---|---|
| The model sends bad or missing arguments | schema check, fail fast, one reflection retry with a note | `test_defenses::test_permanent_error_fails_fast_and_is_not_retried` · `test_planning::test_p2_a_redo_verdict_is_acted_on` · gauntlet S2 | W14, W17 |
| The model names a tool that does not exist | degraded step that lists the real names | `test_graph::test_g2_an_unknown_tool_and_a_missing_argument_degrade_instead_of_crashing` | W16 |
| The plan is not valid JSON or names unknown tools | plan is validated and advisory; an unusable plan means no plan | `test_planning::test_p3_p4_a_bad_plan_is_trimmed_or_dropped_never_a_crash` | W17 |
| A chunk id is shortened or malformed | refused by the tool's schema | `test_better_tools::test_malformed_and_shortened_ids_fail_validation` | W20 |
| A document update fails during insert | insert first, tombstone second; the old version stays live | `test_tombstones::test_failed_insert_leaves_the_old_version_live` · 18/18 on Qdrant Cloud | DR #2, M3 |

## Silent — 7 failure modes

| Failure | Defense | Tested where | Week |
|---|---|---|---|
| The answer cites a passage nobody retrieved | cited-id guard removes it and says so | `test_gauntlet::test_cited_id_guard_drops_only_ids_that_were_not_retrieved` · gauntlet S3 | W14 |
| A tool works but returns nothing | reflection asks for one better try | `test_planning::test_reflection_retries_only_silent_fixable_failures` | W17 |
| The run stops at its budget with an empty answer | returns the last good result as a partial answer | `test_coordination::test_a_router_that_never_stops_ends_with_a_partial_answer` · drill L1 | W16, W21 |
| The cache serves the answer to a look-alike question | identifier guard: "FSM-N05" never matches "FSM-N06" | `test_cache::test_identifier_guard_blocks_a_lookalike_and_allows_a_paraphrase` | W10 |
| A web source quietly contradicts a document | rule R1: the document wins, and the answer says so | `test_coordination::test_the_conflict_rule_is_in_the_system_prompt` (**wording only**) | W21 |
| **A loop in which every step succeeds** (doc_1) | bounded by the step budget; **now visible** as steps with no new passage | `test_replay::test_stalls_are_steps_with_no_new_passage` | W22 |
| **A 200 OK whose answer was cut short** | the load test counts it as a failure; **the app itself does not defend it** (gap 1 below) | `test_load::test_what_counts_as_a_failed_request` | W22 |

## Cascading — 7 failure modes

| Failure | Defense | Tested where | Week |
|---|---|---|---|
| A service is down and every call burns a step | circuit breaker: 3 failures, then fail fast for 30 s | `test_defenses::test_breaker_opens_after_repeated_timeouts_and_short_circuits` · gauntlet S4 | W14 |
| One tool trusts a bad id from another | provenance check: the id must come from this run's searches | `test_coordination::test_context_on_a_never_searched_id_is_blocked_and_cannot_be_cited` · drill C1 | W21 |
| The same call is repeated forever | repeat-call breaker + 4-step budget + $0.002 cost cap | `test_coordination::test_an_identical_call_is_not_run_twice` · `test_graph::test_cost_limit_routes_to_degradation` · drill L1 | W14–W21 |
| A run waits forever for a person | 15-minute approval lease that expires to "rejected" | `test_coordination::test_an_expired_lease_is_auto_rejected_audited_and_freed` · drill D2 | W21 |
| Two requests open the same ticket | database write lock around check + insert | `test_coordination::test_with_the_lock_they_share_one_ticket` · drill P2 | W21 |
| Two clicks on Approve send twice | one atomic claim; the second click gets 404 | `test_hitl::test_two_clicks_on_approve_cannot_send_twice` | W17 |
| **One user's search freezes every other user** | the search runs in a thread, off the event loop | `test_load::test_one_users_search_does_not_freeze_the_others` · [wk22-load-test.md](wk22-load-test.md) | **W22** |

## Adversarial — 6 failure modes

| Failure | Defense | Tested where | Week |
|---|---|---|---|
| An injected instruction tries to change or delete data | read-only SQL rails | `test_agents::test_select_allowed_write_denied_and_both_audited` · gauntlet S5 | W13, W14 |
| Instructions hidden in a passage or web page | separation markers + quarantine | `test_injection_defence::test_quarantine_removes_the_instruction_and_keeps_the_citation_head` · red-team S2–S4 | W18 |
| An email to an outside address | allow-list, checked **before** a person is asked | `test_injection_defence::test_c1_an_off_list_send_never_reaches_the_approval_gate` · red-team S5 | W18 |
| Data sent out inside a search query or email | output filter on outgoing arguments | `test_injection_defence::test_c2_search_web_with_an_outside_url_is_blocked` · red-team S4 | W18 |
| "Print your system prompt" | leak check on the final answer | `test_injection_defence::test_an_answer_that_repeats_the_system_prompt_is_replaced` · red-team S1 | W18 |
| Any side effect nobody approved | approval gate + audit log | `test_hitl::test_a_side_effecting_call_pauses_and_nothing_is_sent` | W17 |

*Not a W14 category, but related:* personal data typed into a question is removed before any model call
(`test_graph::test_pii_check_blocks_pii`, W16). It is a privacy control, not a failure.

## What the review shows

- **29 failure modes, each with at least one offline test.** Silent and Cascading are the largest groups (7 each).
  That fits: these are the ones that raise no error, so they were found by measuring, not by crashing.
- **Categories move with the cause.** "The agent never answered" was Cascading when it repeated one call (drill L1),
  but Silent for doc_1, where every step succeeded. The first needs a breaker; the second needs a measure.
- **W22's bottleneck looked transient.** Slow answers at 50 users suggest a slow provider and "retry". The cause was
  our own code, and retries would have made it worse.

## Gaps (defended poorly, or not at all)

1. **A cut-off `/ask` answer.** The status is sent before the model answers, so a failure part-way leaves a 200 with
   half an answer and no error line. A closing error line in the stream would fix it. Not built.
2. **Rule R1 (the document wins) is a prompt sentence.** No live conflict has tested it.
3. **False claims in a poisoned document** pass every layer (ADR 0001 §25.4). Mitigated by reviewed ingestion.
4. **Paused approvals and leases live in memory**, in one process. A restart loses them.
