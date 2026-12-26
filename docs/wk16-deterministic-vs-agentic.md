# Week 16 — Deterministic vs agentic drill

The W16 activity: for each concern, should it be a **deterministic** node (fixed code that runs the same way every
time) or an **agentic** node (a model decides)? The course's rule: default to deterministic, and use a model only
where judgement is genuinely needed.

## Part 1 — Classification (my blind answers, graded 8/8)

Classified before the answer key was opened, then graded against it on 2026-12-23. The key grades the reason as
well as the letter.

| # | Concern | D / A | My reason | Key | Where it lives in the capstone graph |
|---|---|---|---|---|---|
| 1 | PII scrubbing | D | Enforce redaction before model calls; detection may use ML, but enforcement follows fixed policy. | D ✓ | `pii_check` node (W8 `scrub_pii`: regex + Presidio, names only if proper nouns) |
| 2 | Tool selection | A | Choosing the appropriate tool for an ambiguous request requires judgment; fixed mappings could be D. | A ✓ | `think` node (gpt-4o-mini function calling; KPI 5 measures it) |
| 3 | Cost cap | D | Compare tracked spending against a fixed limit and enforce the stop. | D ✓ | the gate edge → `cost_limit` node ($0.002) |
| 4 | Response wording / tone | A | Adapt language to the user and context within prescribed guidelines. | A ✓ | `think` writes the answer; W15 memory adds the format preference as fixed template text |
| 5 | Schema validation | D | Check required fields, types, and constraints using explicit rules. | D ✓ | `Tool.call` validates arguments with Pydantic inside the `tool` node; a failure is a degraded step |
| 6 | Retry decision | D | Apply predefined retryable-error rules, attempt limits, and backoff; model-led replanning would be A. | D ✓ | W14 `DefensePolicy` + `classify()` inside the `tool` node (not a node RetryPolicy: course bugs G4/G6) |
| 7 | Summary generation | A | Decide what matters and synthesize retrieved information into a coherent answer. | A ✓ | `think`, after the observations; the cited-id guard in `finish` checks the result |
| 8 | Escalation routing | D | Route cases to a human when defined confidence or policy conditions trigger, even if confidence estimation uses a model. | D ✓ (the key accepts a well-argued A) | not built yet: W17 (human in the loop); today the side-effect block refuses instead of escalating |

**What made the reasons strong:** four of them separate the part that may use a model from the part that must be
enforced:
- PII: ML can *detect*, but redaction is *enforced* by policy.
- Escalation: a model can *estimate confidence*, but the *routing* is a rule on it.
- Tool selection: a fixed mapping would be D; the ambiguous case is A.
- Retry: rule-based retry is D; model-led replanning would be A.

That is the enforce-vs-judge test the course is after, and it matches how the graph is built: an agentic `think`
node bracketed by deterministic guardrails.

## Part 2 — Wrong-default failures

*(to do: two concrete failures, one concern made agentic that should be deterministic, one the other way round)*

## Part 3 — A capstone concern

*(to do: one concern from the capstone, enforcement or judgement, the node type and the deciding reason)*
