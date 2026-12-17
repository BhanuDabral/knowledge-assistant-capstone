# RAG failure taxonomy — four primary runtime buckets

> Drafted by Claude Code for W12 (adapted from the course package to this capstone) — review and reword.

**Classify first, fix second.** "The answer is wrong" is a symptom, not a diagnosis: the same symptom has different
causes. The four buckets localise a failure **from the trace** (`python scripts/trace_query.py --golden gNNN`):
find the **first** stage whose output is wrong.

| Bucket | What went wrong | Look at (trace stage) | Typical tell | Smallest fix to try (test against the golden set) |
|---|---|---|---|---|
| **retrieval** | the right chunk never reached the prompt: recall miss (absent) or precision noise (outranked) | `retrieve` (`rerank`) | `relevant: [false, …]`; the answer chunk ranks just below k; distractors on top | k, query rewriting for multi-hop, chunking (lists split from their lead-in), hybrid/rerank weights |
| **generation** | the right chunks were there, but the answer is wrong or adds claims | `generate` | retrieval healthy, answer contains a claim in no chunk; RAGAS faithfulness low with precision/recall high | temperature, a tighter grounding rule, a smaller model swap is NOT the first move |
| **prompt** | the assembled prompt is broken | `prompt` | `has_grounding_instruction: false`, wrong template / system prompt file, context truncated | restore the template (data/prompt-v2.txt, src/rag/prompt.py) |
| **infra** | the plumbing failed | `cache`, `generate` (`ok: false`) | cache HIT for a different question; a timeout / API error; 429 "no credits"; Qdrant "connection reset" | cache invalidation (W10), retries + timeouts (W8: 60 s), account credit, resume the cluster |

**Rules that save time**
- **Retrieval before generation.** If the evidence was missing or ambiguous, a wrong answer is a retrieval failure
  even when the model "made something up" (W12 own-system case: g011).
- **A page-level hit is not proof the answer text was retrieved.** g011 scored a page hit@3 because a chunk touched
  page 30, while the answer list sat in the next chunk (rank 4). Read the chunk, not just the page.
- **Infra failures masquerade.** A stale-cache hit reads as a fluent wrong answer (drill S5); the trace shows
  `cache_hit: true` and no retrieve/generate stages.

**Beyond the runtime pipeline** (diagnosed elsewhere, not from one trace): ingestion / data quality (W8: parsing,
chunking, PII scrubbing), access & security, evaluation / reference defects (W11: golden labels too narrow, judge blind
spots, RAGAS false negatives), and user input / policy (out-of-scope or false-premise questions: g017, g019, g020).

Practice: `python scripts/debug_drill.py list | run S1 | grade S1 retrieval` (offline, $0).
