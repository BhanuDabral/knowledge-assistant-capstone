# W12 activity — The debugging drill: six broken RAG queries

> Drafted by Claude Code for the W12 activity — review and reword. Classified from the traces first, then checked
> with the grader: **6/6 correct** (`docs/debugging/wk12-drill-grades.txt`). Reproduce: `python scripts/debug_drill.py run S1`.

| # | Symptom (one line) | Bucket | Trace evidence (what tipped me off) | Root cause | Smallest fix |
|---|---|---|---|---|---|
| S1 | Multi-hop answer covers remote work, not the in-person meetings | **retrieval** | `retrieve`: only `g015-a` (0.556); `g015-b` absent; two distractors at **0.0** fill the top 3 | Recall miss: the second hop never retrieved | Raise top-K or expand the query for multi-hop questions; test on the golden set |
| S2 | Fluent answer about the office kitchen, asked about BYOD | **retrieval** | `retrieve`/`rerank`: `kb-441`, `kb-887`, `kb-203` at **0.90 / 0.85 / 0.80**; no `g004-*` chunk at all | Precision failure: distractors outrank the relevant chunks | Retune hybrid weighting / the reranker (or chunk size) so relevant chunks win |
| S3 | Mostly right, plus a "150% of salary" cash-out no policy has | **generation** | `retrieve` healthy (`g001-a`, `g001-b`), grounding instruction **true**; the answer has a claim in no chunk | Hallucination despite correct context | Lower temperature / tighten the grounding constraint; leave retrieval alone |
| S4 | Correct incident steps + "post it in #general Slack" | **prompt** | `prompt`: `has_grounding_instruction: false`; retrieval healthy | The template lost its "answer only from context" line | Restore the grounding instruction in the template |
| S5 | Asked about working from home; told the standard hours | **infra** (stale cache) | `cache`: **HIT**, `cached_for_question: g003`; only 2 stages, retrieve + generate never ran | A cached answer for another question was served (key collision / not invalidated) | Fix the cache key / invalidate on update (tie to tombstones + kb_version, W10) |
| S6 | No answer; slow, then an error | **infra** | `generate` **✗**, `OpenAI timeout after 30000ms`, `retries: 0`; total 30,199 ms | Model call timed out with no retry | Retry with backoff + a timeout budget; check API health |

**The two that masquerade:** S5 looks like a generation failure (a fluent wrong answer) but the trace has no
generation at all; S4 looks like a hallucination (S3) but the prompt line is what changed. In both, reading the
trace beats reading the answer. (The capstone's own W10 cache has the same S5 risk; its defences: clear-on-update
and the identifier guard; a words-only collision like S5's would still pass the guard, which is why evals bypass the
cache and the W10 runbook covers stale hits.)

**Retrieval before generation:** S1 and S2 produce wrong answers from a model that did its job with what it was
given; fixing the prompt or the model there would hide the cause.

The same workflow on my own system: `docs/wk12-debug-trace.md` (g011).
