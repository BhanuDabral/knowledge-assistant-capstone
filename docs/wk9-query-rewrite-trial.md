# W9 Stretch — Query rewriting trial

> Drafted by Claude Code from the W9 runs — review and reword.

**Technique tried:** HyDE (hypothetical document embeddings), `src/rag/query_rewrite.py`
**Reason for choice:** the failure analysis (`docs/wk9-failure-analysis.md`) found two genuine retrieval failures
caused by a vocabulary gap: g008 ("created to perform" vs the source's "to help organisations apply") and g017
("consumer notifications" vs "the function of their product that requires…"). The Growth Guide maps synonym or
phrasing mismatch to HyDE. The questions are not short (so HyDE's main use case is weak) and have one reading
each (so multi-query fits less); step-back targets specific-vs-general gaps, which none of the failures showed.

**How:** gpt-4o-mini (temperature 0.3) drafts a one-paragraph answer "in the style of Singapore AI and
data-governance guidance"; its embedding replaces the question's for the dense search. BM25 and the cross-encoder
still use the original question. Measured with `scripts/measure_retrieval.py --hyde`, **twice** (the drafts vary).

## Results

Retrieval on the 18 answerable golden questions, `capstone_chunks_v2`:

| Metric | Core default (dense) | + HyDE, run 1 | + HyDE, run 2 | Delta |
|---|---|---|---|---|
| hit@3 (precision@3) | 15/18 | 12/18 | 15/18 | −3 to 0 |
| hit@5 | 17/18 | 17/18 | 17/18 | 0 |
| MRR@10 | 0.778 | 0.733 | 0.729 | −0.05 |
| Cost per query | $0.000164 | +$0.000094 (draft + embedding) | | +57% |
| Latency | ~3.1 s answer | +3.15 s median (draft + embedding) | | ~2× |

HyDE combined with the other modes (dense_rerank, hybrid, hybrid_rerank) scored hit@3 13–15/18 and MRR 0.61–0.68,
no better than without it.

Per question (rank of the first relevant chunk, dense → HyDE run 1 / run 2): improved g009 (2 → 1/1), g013 (3 → 1/1);
worse g001 (1 → 4/4), g010 (2 → 4/3), g015 (1 → 5/3); **g008, the case it was chosen for, got worse (6 → none in
the top 10, both runs)**; g017 unchanged (1 → 1/2), and its draft repeated the false premise ("three key elements").

## Verdict

[ ] KEEP — precision lift justifies cost/latency
[x] **DROP** — no improvement on average, unstable between runs, worse on the target failure, doubles latency
[ ] KEEP BUT CONDITIONAL — only apply for [specific query pattern]

## Reasoning

- The drafts are fluent but generic: for g008 the hypothetical answer talks about "operationalising FEAT across
  sectors", which pulls the search toward every document that mentions FEAT, not the Veritas methodology itself.
- A false premise survives rewriting: the draft for g017 lists three elements, because the question asked for three.
- The drafts vary between runs (hit@3 12 vs 15), so a gain on one run would not be evidence; with retrieval
  deterministic otherwise, HyDE adds noise to the one stage that had none.
- The failure analysis points at ingestion (lists split across chunks) and gold labels, not query wording, as the
  higher-leverage fixes. `query_rewrite.py` stays in the repo, unwired, so the trial can be repeated.
