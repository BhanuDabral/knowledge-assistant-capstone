# W17 activity — the HITL-pattern drill

My answers were written blind, before the answer key was opened. Grading against the key came afterwards.

## Part 1 — gate it or not, and which pattern

| # | Action | AUTO / GATE | Primary HITL pattern | Why |
|---|---|---|---|---|
| 1 | `search_web(query)` | **AUTO** | 4 – Reversibility | Read-only operation with no persistent changes, assuming the query contains no sensitive data |
| 2 | `send_email(to, body)` | **GATE** | 1 – Approval gate | Once delivered, an email cannot reliably be recalled |
| 3 | `query_sql` (read-only `SELECT`) | **AUTO** | 4 – Reversibility | An authorised read-only query does not modify the database |
| 4 | `delete_record(id)` | **GATE** | 1 – Approval gate | Permanent deletion could cause unrecoverable data loss |
| 5 | `charge_card(amount)` | **GATE** | 1 – Approval gate | A financial transaction requires authorisation, and a refund cannot fully undo its consequences |
| 6 | Answer with 55% confidence | **GATE** | 2 – Confidence threshold | Assuming an 80% minimum confidence threshold, the answer requires human review |
| 7 | Request outside the agent's scope | **GATE** | 3 – Escalation | A qualified human should handle requests beyond the agent's authorised scope |

**Score: 7/7.** Every AUTO/GATE call matches the key, each with a sound reason, and every pattern matches too.

| # | Key | Note |
|---|---|---|
| 1 | AUTO · reversibility | Matches. My caveat about sensitive data in the query goes beyond the key. It is the W18 capstone gap C2: `search_web` would have sent the user's question out inside a URL, and the output filter now blocks that |
| 2 | GATE · approval gate (+ audit) | Matches. The audit half is in Part 2 |
| 3 | AUTO · reversibility | Matches |
| 4 | GATE · approval gate (+ audit) | Matches |
| 5 | GATE · approval gate (+ audit) | Matches |
| 6 | GATE · confidence threshold | Matches. The key's example threshold is 0.7; 0.8 is equally valid. The key adds that low confidence is a routing signal, not an error |
| 7 | GATE · escalation (KPI #8) | Matches. The capstone has no out-of-scope escalation route yet: KPI 8 counts approval requests only (ADR 0004 §M3.9 item 1) |

## Part 2 — the audit fields

> I would log five fields for every approval decision: timestamp, approver identity, tool name, tool arguments and
> decision (approved/rejected). Compliance (W28) requires this audit trail to establish accountability, demonstrate
> authorisation and reconstruct events during investigations or regulatory audits.

**Grade: full marks.** All five fields match the key's (timestamp, user_id of the approver, tool_name, args,
decision), and the rationale is the key's point that irreversible actions must be attributable and reviewable after
the fact.

The key also suggests a sixth field, the **resulting action**. The capstone's `data/approval_log.db` records the
five fields plus `thread_id`, `requested_by` and `raw_decision`, but not what happened after an approval. The
outbox row for a sent email is kept separately, with no link back to its approval. Linking the two is a small
follow-up.

## Part 3 — the capstone

> **Tool:** `send_answer_email`.
>
> **(a) Reversible or irreversible?** Irreversible in production. Once an email containing a generated answer and
> its citations is delivered, the information cannot reliably be withdrawn. My capstone currently simulates
> delivery through a local outbox.
>
> **(b) Patterns:**
> - **1 – Approval gate:** display the recipient, subject and email body for human approval before sending.
> - **4 – Reversible vs irreversible:** classify email delivery as an irreversible action requiring approval.
> - **5 – Audit trail:** record every approval and rejection for accountability and traceability.
>
> **(c) Why a human makes the final call:** a human must verify that the generated answer is appropriate for the
> intended recipient, because an incorrect disclosure of confidential information cannot be undone, even when the
> agent is highly confident.

**Grade: Strong.** The answer meets every criterion in the key's rubric:
- a specific tool from this capstone;
- classified correctly on the reversibility test, with an honest note that delivery is simulated today;
- an approval gate plus an audit trail;
- one clear reason why a person decides.

It matches what W17 built (ADR 0008): `interrupt()` shows the exact arguments, and `POST /agent/approve` resumes
the graph. Since W18, the allow-list runs *before* the gate, so a person is never asked to approve an unlisted
recipient.

**Overall band: Strong**, the key's top band: a correct table with sound reasons, audit fields with the compliance
rationale, and a capstone tool gated on the reversibility test.
