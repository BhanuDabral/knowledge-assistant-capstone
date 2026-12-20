# DR #2 One-Pager: Singapore AI & Data Governance Assistant

**Bhanu Dabral** · Capstone Milestone 2 · Phase 2 (W6–W12)

## What I built in Phase 2

A grounded RAG assistant over 15 public IMDA, PDPC and MAS publications, served by FastAPI and Streamlit.
Documents are PII-scrubbed and split into sentence-aware chunks that keep source, page and section, then
embedded into Qdrant (5,230 chunks). Every answer
cites the chunk ids it used, and ids that were not retrieved are dropped. A semantic cache sits in front of
retrieval; behind it, documents are updated and deleted through reversible tombstones. The W5 judge, RAGAS and a
refusal classifier run as a pytest regression gate.

## Architecture decisions

- **text-embedding-3-small:** 3-large's +0.13 accuracy sat inside the ±0.25 judge noise, at 6.5× the price.
- **Sentence-aware 500-character chunks:** found one more cited page than a fixed window (15/18 vs 14/18);
  heading-split chunks scored worse.
- **Qdrant, not NumPy or Chroma:** persistence, payload filters and HNSW.
- **Dense top-3:** hybrid BM25 + reranking and k = 5 were measured against rules written beforehand; neither met them.
- **Cache at 0.95 plus an identifier guard:** look-alike questions (FSM-N05 vs N06) score above 0.95.

## KPI movement from W6 to W12

| KPI | W6 | W12 |
|---|---|---|
| Retrieval hit@3 (page) | 14/18 | 15/18 (0.83) |
| Task success | 9/20 (my blind grading) | 8/20 (judge) |
| Grounded response | 11/17 (support judge) | 0.66–0.69 (RAGAS faithfulness) |
| Hallucination (1 − faithfulness, proxy) | not measured | 0.31–0.34 |
| Cost / query | $0.00018 | $0.00017 · $0.0000004 on a cache hit |
| Latency p50 / p95 | 2.81 / 3.52 s | 2.75–3.08 / 3.3–3.5 s |

The quality instruments changed at W11, so W6 and W12 quality figures
are not directly comparable. Quality held while the system gained PII scrubbing, safe updates and a regression
gate. Cost and latency fell sharply, but only for repeated questions.

## Key trade-offs

- I shipped the cheapest, fastest configuration that nothing beat beyond the noise, accepting that retrieval
  remains the constraint.
- Managed Qdrant costs ~106 ms per query, a key to manage and a free tier that pauses.
- The cache misses some paraphrases so that it never serves a look-alike question's answer; any KB change clears it.
- Tombstones make updates reversible, but the collection grows.
- With 18 answerable questions, one question is 5.6 points, so I compare runs per question (k = 5: 4 gained,
  2 lost, p = 0.69).

## What I would do differently

- Write adoption rules and paired comparisons before the first experiment, not from W11 onward.
- Build a larger golden set with a held-out half from the start.
- Test the update flow's failure paths early. DR #2 found a window where an updated document had no live version
  (fixed; tested offline only).
- Test refusal wording on edge questions sooner. Prompt v2 redirected users to the wrong publication; v3 and v3.1
  were measured and not adopted.
- Fix list chunking (keep a list with its lead-in) before tuning retrieval modes.
