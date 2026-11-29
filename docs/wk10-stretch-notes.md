# W10 Stretch B — cold-start cache primer

> Drafted by Claude Code from the run results — review and reword. Run: `scripts/cold_start_prime.py`
> (console `docs/kpi/wk10-cold-start-console.txt`, numbers `docs/kpi/wk10-cold-start-results.json`, every primed
> answer `docs/wk10-cold-start-primed.md`). Stretch A (LLMLingua) not attempted: ~500 MB install, groundedness
> risk on regulatory text, and the app's prompts are only ~666 tokens (ADR 0001 §16).

**Verdict: DROP** as an automatic step before go-live. **KEEP the script** for one narrow use, below.

## What was tried

1. **Generate:** gpt-4o-mini wrote 2 FAQ-style questions per live document (15 documents → 30 questions) from the
   document's title and 4 chunks spread through it (`data/cold_start_questions.jsonl`).
2. **Prime:** each question went through `rag_answer` (dense, k = 3, prompt v2) with the cache on, into a separate
   database (`data/cache_primed.db`): the app's cache was not touched.
3. **Filter:** an answer that declines is removed again: a cached "I don't know" would be served with confidence.
4. **Measure:** could the primed cache serve the golden questions or their hand-checked paraphrases? (Shipped
   settings: 0.95 + identifier guard; peeks only.)

## Results

| | |
|---|---|
| Questions primed | **27** of 30 (3 declined and removed) |
| Cost / time | **$0.0049** / 76 s |
| Golden questions + paraphrases the primed cache would serve | **0 / 40** |
| Best similarity of any probe to any primed question | **0.764** (median 0.554) |

The closest pair: the g010 paraphrase ("What best practices should third-party Service Providers follow…") vs the
primed "What are the key obligations under the PDPA when using personal data in AI systems?", 0.76. A hit needs
≥ 0.95 *and* the same identifiers: in practice, nearly the same words. Synthetic questions written from a
document's text don't use the words employees use, so they never get close.

**The decline filter mattered:** 3 of 30 questions, each written *from its own document's chunks*, were still
declined, because retrieval didn't bring back the chunk they were written from (e.g. "key updates in version 1.5 of
the Agentic AI framework"). Without the filter, three confident "I don't know" answers would have been pre-cached.

## Why DROP

- **No benefit measured:** 0/40 at the shipped threshold. First-week cost is tiny anyway: $0.00017 per query.
- **Risk:** 27 answers would be served without a person having read them. The review file exists for that, and a
  review costs more than the ~$0.005 the cache would save.
- At 0.90 (not shipped) the result would be the same: the best probe is 0.76.

## When it is worth it (KEEP the script for this)

When the UI offers **clickable suggested questions** (e.g. "What are the four FEAT principles?"), the user sends the
primed text exactly: similarity 1.0, a guaranteed hit, and the suggestions' answers can be reviewed once. Run with
`--db data/cache.db` after reviewing `docs/wk10-cold-start-primed.md`, and again after every cache clear (each
document update clears the cache). That needs a UI change: a W11+ candidate, not built here.
