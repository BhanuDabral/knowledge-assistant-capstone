# W21 — the distributed primitive: an approval lease

**Choice: a lease on pending approvals** (`src/agents/coordination.py` `ApprovalLease`, used by
`src/agents/graph.py`). Stretch, a second primitive: a SQLite write lock on escalation dedupe
([wk21-stretch.md](wk21-stretch.md)).

## Where a primitive is needed, and where it is not

The course's rule: *sequential graphs need zero locks.* The agent's graph is sequential. One run executes one
node at a time, and every list in its state (`steps`, `history`, `approvals`, `reflection_log`) already uses an
`operator.add` reducer. So there is no last-write-wins bug inside a run, and **no lock is added to the graph
state**.

Concurrency is real in one place: **the API.** FastAPI runs each request in its own thread (`asyncio.to_thread`),
so two requests can touch the same shared resource at once. The capstone has three such resources:

| Shared resource | Who contends | Before W21 | Decision |
|---|---|---|---|
| A paused run waiting for approval (`GraphAgent._pending`) | two Approve clicks; an Approve and nobody | **lock** (W17): one atomic pop, so a tool runs once | **upgrade to a lease** (this page) |
| The escalation ticket table (`data/escalations.db`) | two requests escalating the same question | check, then insert, with no lock: a race | **write lock** (stretch) |
| The approval audit log (`data/approval_log.db`) | concurrent decisions | append-only inserts, so no conflict | nothing to add |

## Why a lease, and not a lock, consensus or arbitration

- **A lock** answers "who may decide now?". W17 already has one: `resume_events` pops the paused run under a
  `threading.Lock`, so whichever click arrives first wins and the second gets 404. A lock cannot handle a holder
  that **disappears**. If nobody ever decides, the paused run, its checkpoint and its pending email stay forever.
  That is the single-agent version of deadlock: a wait with no bound.
- **A lease** is a lock with an expiry. The paused run holds a claim on its approval: `holder` = the thread,
  `expires_at` = granted + 15 minutes. Inside the lease, nothing changes (W17's lock decides as before). Past it, the
  claim is void, and the system does three things:
  1. writes an audit row `decision = expired`, `decided_by = policy: approval lease expired after 900 s`, with the
     original requester;
  2. frees the checkpoint;
  3. refuses a late Approve with `LeaseExpired`, so the API answers **410 Gone** and nothing is sent.
- **Consensus** (several parties agree on a value) is for replicated state. We have one process and one value per
  approval.
- **Arbitration** (a referee picks between conflicting writers) is for writers that disagree. Here the conflict is
  "decided vs never decided", which an expiry settles without a referee.

## Design details

- **Expiry fails closed.** An expired approval is a rejection, never an approval. The email is the one
  side-effecting tool, so silence must not send it.
- **No background thread.** Stale leases are swept lazily: on every new run, every resume and every `pending()`
  call (which `GET /approvals` uses). App-scale, not infra-scale. The cost is that an expired lease is only
  *recorded* when the next request arrives. The decision is still correct, because `resume` sweeps before it
  looks.
- **Sweep and Approve can't both win.** Both pop under the same lock: whichever pops first owns the run. That is
  the explicit conflict rule (ADR 0001 §28).
- **15 minutes** comes from the W21 decision: long enough for a reviewer at a desk, short enough that a paused run
  does not outlive the session. It is a constructor argument (`approval_lease_s`); `None` restores the pre-W21
  behaviour, and the drill uses that for its "before" arm.
- **Visible.** `GET /approvals` returns `lease_s` and each waiting run's `expires_in_s`.

## Evidence

- `tests/test_coordination.py` group 3 (8 tests):
  - expiry with a visible countdown;
  - the audit row and the freed checkpoint;
  - a decision inside the lease;
  - `lease_s=None` waits forever;
  - the sweep runs once only;
  - the API returns 410.
- `docs/wk21-failure-runs/D2.json`:
  - before: still waiting after 30 days, and a late Approve **sends**;
  - after: expired at 15 min 1 s, audited `expired`, and a late Approve sends nothing.

## Limits

- Leases live in memory, like W17's checkpointer: an API restart loses paused runs, so they can't expire, and
  can't be approved either. The fix is the same as for the checkpointer: a SQLite-backed store, which needs a new
  package.
- One process only. With several API workers, both the lease and the lock would have to move into the shared DB.
