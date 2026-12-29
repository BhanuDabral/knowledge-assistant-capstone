# W21 stretch — a second primitive: a write lock on escalation dedupe

## The race

`escalate_to_human` (W20) reuses an open ticket for the same question and reason, so retries are safe. The check
and the insert were two separate statements:

```text
request A: SELECT open ticket for key K → none
request B: SELECT open ticket for key K → none      (A has not inserted yet)
request A: INSERT ticket #1
request B: INSERT ticket #2                          ← two tickets for one question
```

Python's `sqlite3` opens a transaction only at the first INSERT, so the SELECT ran outside any lock. The API serves
requests in parallel threads, so two people asking the same out-of-scope question at the same moment could hit
this.

## The fix

`EscalationLog.open_ticket` now runs the check and the insert inside **`BEGIN IMMEDIATE`**. SQLite's write lock is
taken *before* the check. The second request waits (up to the 5 s busy timeout), then sees ticket #1 and reuses it.
This is a lock and not a lease, because the holder can't vanish while holding it: the transaction lasts
milliseconds, and SQLite releases the lock if the connection dies.

`EscalationLog(lock=False)` keeps the old code path for the drill's "before" arm.

## Tested

| Where | Result |
|---|---|
| `tests/test_coordination.py::test_without_the_lock_two_simultaneous_requests_open_two_tickets` | 2 tickets (the race reproduced, with a 0.2 s pause injected between check and insert) |
| `tests/test_coordination.py::test_with_the_lock_they_share_one_ticket` | 1 ticket |
| `tests/test_coordination.py::test_the_lock_keeps_single_request_behaviour` | sequential reuse unchanged |
| `docs/wk21-failure-runs/P2.json` | before 2 tickets · after 1 ticket, `[[1, false], [1, true]]` |

**Cost:** none measurable. One escalation is one short transaction, and escalations are rare: 0 in 80 golden
answers in W20.
