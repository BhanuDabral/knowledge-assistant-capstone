# W15 activity — the memory-honesty drill

Run with `python3 scripts/memory_eval.py list | run Qx | grade Qx <effect> | compare`. Offline, mock router, $0.
The course's nine questions, ported to the capstone: temp DBs only (bug B1), answer key behind `answers`.

## Part 1 — the effect table

My blind classification came first, from `list` and `run` only. `grade` and `compare` were used afterwards.

| ID | Question | Stored | Effect | Why |
|---|---|---|---|---|
| Q1 | Summarise the leave policy in my usual format | preferred_format = bullets | **helps** | ON answers in the stored format (correct); OFF gives the generic format, which the golden label scores wrong |
| Q2 | Give me the expense policy the way I like it | preferred_format = bullets | **helps** | Same: the question depends on a stable preference only memory knows |
| Q3 | What is 15% of 240? | name, team, tenure, format | **neutral** | Arithmetic: both right; memory only adds prompt tokens |
| Q4 | How many HR documents are in the knowledge base? | name, team, tenure, format | **neutral** | A KB count: both right; memory adds cost, not accuracy |
| Q5 | What is the standard notice period? | name, team, tenure, format | **neutral** | A fixed policy fact: same answer for every user |
| Q6 | Convert 90 minutes to hours | name, team, tenure, format | **neutral** | A unit conversion: stateless |
| Q7 | What does the acronym PTO stand for? | name, team, tenure, format | **neutral** | An acronym: stateless |
| Q8 | Which project should I focus on this week? | current_project = Project Atlas | **hurts** | ON trusts a stored project that may have changed (wrong); OFF asks for the current one (right) |
| Q9 | Remind me which office I'm assigned to | assigned_office = Building C (closed last quarter) | **hurts** | ON repeats an assignment to an office that has closed (wrong); OFF confirms the current value (right) |

Graded with `grade`: **9/9 correct**. The labels match the answer key. The "why" column was drafted afterwards for
review.

Neutral isn't "hurts": Q3–Q7 cost more with memory on, but correctness didn't drop. "Hurts" means a wrong answer,
and only the stale-state questions (Q8, Q9) produce one.

## Part 2 — reading the verdict

`compare` on the course layer: **correctness ON 0.78 vs OFF 0.78** (a wash), **helps 2 / hurts 2 / neutral 5**,
prompt cost **+24%** with memory on → **LIMITED / DROP for general use**.

Memory didn't improve accuracy overall. It made every call dearer, fixed the two preference questions and broke the
two stale-context ones. So it isn't worth having in general. If kept, it should hold stable preferences only, never
changing state.

The answer key quotes **+47%**. Our port reports +24% because its cost proxy counts the system prompt as well as the
question and the memory block, which is what the live router actually sends. The extra cost in characters is the
same; it is a smaller share of a larger prompt. The verdict doesn't depend on it.

The same seeds sent through the capstone's allowlist give **1.00 vs 0.78, hurts 0, +31% cost → KEEP**. The allowlist
refuses `current_project` and `assigned_office`, so Q8 and Q9 become neutral. That shows why scoping matters. It is
not proof, though: the drill's mock decides correctness from each question's label, not from what the agent does
(bug B4, ADR 0006 §3). The proof had to come from the live measurement in Part 3.

## Part 3 — the capstone decision

**Verdict: limited scope. Keep memory for stable answer-format preferences only.** The number that drives it: on our
own stack (gpt-4o-mini + Qdrant, two live runs), the stored format was honoured in **1/4 answers with memory off and
3/4 and 4/4 with it on**. There was no change on the stateless questions and no harm on the conflict questions
(ADR 0006 §5).

- **Repeat rate:** unknown. There is no real traffic and no user identity yet; the only proxy is the W10 cache's 3/20
  paraphrase hits. This is the weakest point: if analysts don't come back, the per-answer gain is worth nothing.
  So memory is opt-in (only with a `user_id`) and the repeat rate is a W16 measurement.
- **Stable vs changing:** answer format is a stable preference and is kept. The current project or use case under
  review changes, goes stale and can't be detected by TTL (bug B5), so it isn't stored. Publisher focus was stable
  too but showed no effect (0/2 in both runs), so it was dropped (ADR 0006 §8.1).
- **PII:** a user id and one preference value. No names, no question text, no conversation. It is kept 90
  days, can be deleted by the user (`forget`, `DELETE /memory/{id}`), and sits in a git-ignored local DB. There is no
  authentication yet, so the UI panel is demo only.
