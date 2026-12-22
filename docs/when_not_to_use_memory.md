# When not to use memory — the four criteria, applied to the capstone

The W15 rule: **the default is no memory.** A memory layer costs prompt tokens on every call, stores personal
data, and can be wrong in a way the model believes. It has to earn its place with a measurement. These are the
four anti-patterns from the course, and what each one means for this project.

| # | Don't use memory when… | Test | Capstone |
|---|---|---|---|
| 1 | **The task is stateless.** The answer doesn't depend on who asks. | Would two different users want different answers to this exact question? | Most questions are stateless: "How many documents did MAS publish?", "15% of 890". The memory block can only add tokens here. Measured: 4/4 stateless questions unchanged ON vs OFF, in both runs |
| 2 | **Users rarely come back** (low repeat rate). | What share of sessions come from a returning user? | **Unknown**: no real traffic and no user identity. The nearest signal is the W10 cache (paraphrase hits 3/20). This is the biggest uncertainty in the decision |
| 3 | **It would persist personal data you don't need** (privacy, PDPA). | What is stored, why, for how long, and can the user delete it? | We store only one preference value per user id. No names, no question text, no conversation. TTL 90 days; `forget` and `DELETE /memory/{id}`; git-ignored DB. No auth yet, so it's demo only |
| 4 | **The fact changes** (stale context). | Is it true next month? Who tells the system when it stops being true? | "Current project" or "the use case I'm reviewing" goes stale, and TTL can't tell (it measures the write's age, not truth: bug B5). Not stored. Only stable preferences are allowed |

## What passes the test here

A **stable preference** that changes how an answer is shaped, not what it says:

- `answer_format`: bullets or prose. Measured: OFF honoured it in 1/4, ON in 4/4 (run 2) and 3/4 (run 1).
- `publisher_focus` (MAS, PDPC or IMDA) was stable too, but measured no effect (0/2 in both runs), so it was
  dropped. Stable isn't enough: it also has to change the answer (ADR 0006 §8.1).

## How to decide next time

1. Write the rule before the run: the gain you need, and what counts as harm.
2. Measure ON vs OFF on the real stack, twice, including stateless questions (harm) and conflict questions
   (where the stored preference should lose).
3. Hand-check the passes. A mechanical check can pass a broken answer: in W15 a step-budget stop passed the
   "prose" check.
4. Keep the scope as narrow as the evidence. Expose memory only if the verdict says keep.

Evidence: ADR 0006 §5, `docs/eval/runs/w15-mem-1.md` and `w15-mem-2.md`.
