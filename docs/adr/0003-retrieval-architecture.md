# ADR-0003: Retrieval architecture — embedding model, chunker, vector store

- **Status:** Accepted at M2 (W12, after DR #2) · drafted W7, extended W8–W12
- **Date:** 2026-11-14 · locked 2026-12-20
- **Author:** Bhanu Dabral
- **Related:** ADR 0001 §4 (Phase 2 comparison design), §12 (W6 naive RAG), §14–§19 (W8–DR #2); `docs/kpi/wk7-snapshot.md` … `wk12-snapshot.md`



## 1. Context

W6 shipped naive RAG: `text-embedding-3-small`, a fixed 500/50 character window, cosine top-3 over a NumPy
matrix held in memory. W7 asks two questions about the retrieval layer, without changing what the app does:

1. Which **embedding model** and **chunker** should the capstone use? (measured, not assumed)
2. Should the vectors move from a NumPy matrix to a **vector database**, and which one?

Every option was run through the W6 harness (`scripts/run_rag_eval.py`): 20 golden questions, gpt-4o judge
(rubric v2, unchanged so W7 is comparable with W6), citation support, refusal checks, latency and cost.

## 2. Decision (W7)

The W7 decision, as made. What ships at M2, after W8–W12 refined it, is in §8.

| Layer | Choice | Was (W6) |
|---|---|---|
| Embedding model | **text-embedding-3-small** (1,536 dims, $0.02 / 1M tokens) | same |
| Chunker | **sentence-aware**, ≤ 500 characters, whole sentences only | fixed 500/50 window |
| Vector store | **Qdrant Cloud** (free tier), collection `capstone_chunks`, 5,228 points | NumPy matrix in memory |
| Distance | **cosine** | cosine (dot product on unit vectors) |
| Index | HNSW, Qdrant defaults (m = 16, ef_construct = 100); search with **hnsw_ef = 256** | linear scan |
| Payload | chunk id, source, page span, text, embedder, chunker (ready for W8 filters) | JSON file |

Selected with `PIPELINE_RAG_INDEX=qdrant:capstone_chunks`; the W6 NumPy index stays as the reference backend
(`PIPELINE_RAG_INDEX=data/index/medium`), and the W6 vectors are kept in Qdrant as `capstone_w6_baseline`.

## 3. Evidence: the embedder × chunker grid

| Embedder × chunker | Chunks | Doc hit | Page hit | Accuracy (judge, 1–4) | Fully supported | Unneeded refusals | Cost / q |
|---|---|---|---|---|---|---|---|
| **3-small × fixed (W6 baseline)** | 4,428 | 17/18 | 14/18 | 2.55 · repeat 2.35 → **2.45** | 11/17 · 10/17 | 1/18 | $0.00018 |
| **3-small × sentence (chosen)** | 5,228 | 17/18 | **15/18** | 2.55 | 9/17 | 1/18 | $0.00017 |
| 3-large × fixed | 4,428 | 17/18 | 15/18 | 2.50 | 10/17 | 1/18 | $0.00018 |
| 3-large × sentence | 5,228 | 17/18 | 15/18 | 2.70 · repeat 2.45 → 2.58 | 10/17 · 11/17 | 1/18 | $0.00017 |
| local MiniLM × fixed | 4,428 | 17/18 | 12/18 | 2.35 | 8/15 | 3/18 | $0.00018 |
| local MiniLM × sentence | 5,228 | 17/18 | 11/18 | 2.00 | 6/17 | 1/18 | $0.00017 |

**On Qdrant (the chosen default, `qdrant:capstone_chunks`):** the full eval retrieved exactly the same chunks as
the NumPy index for 20/20 questions; accuracy 2.70 (NumPy, same retrieval: 2.55), fully supported 10/17, refusals
2/2 correct and 1/18 unnecessary, $0.00017 per query, p50 3.13 s / p95 3.91 s. The UI's stream path on Qdrant:
accuracy 2.25, passage named in 16/20 answers (inline citations, W7), 2/18 unnecessary refusals.

**Run-to-run noise with retrieval:** the same configuration moved 0.20–0.25 in accuracy between two runs
(retrieval itself is deterministic: page hits were identical across repeats; generation and the judge vary).
Identical retrieval on NumPy and Qdrant still scored 2.55 vs 2.70. Differences smaller than about 0.25 are not
evidence of a better configuration.

## 4. Why these choices

- **Embedding model: keep 3-small.** Document hit is identical in all six cells (17/18, the same g008 miss),
  so the embedder is not the bottleneck for finding the right document. 3-large's best cell averages 2.58 over
  two runs against the baseline's 2.45: a +0.13 gap inside the 0.20–0.25 noise, for 6.5× the embedding price
  (index build $0.055 vs $0.008). The deck's rule (lowest cost within 1–2 points of the best) picks 3-small.
- **Chunker: sentence-aware.** It finds the cited page once more (15/18 vs 14/18) in every run with both OpenAI
  models (retrieval is deterministic, so this is not noise), at equal accuracy and slightly lower cost per query
  (shorter passages). Chunks end on sentence boundaries, so the passages users see read cleanly. Trade-off
  accepted: 18% more chunks (5,228 vs 4,428), and its single run had 9/17 fully supported answers vs 11/17 (within
  the noise; watch it in W8).
- **Vector store: Qdrant.** Persistence and a service the API calls, HNSW for scale, payload filters that W8
  needs, and a free cloud tier. Migration changed nothing: every golden question returns the same top-3 chunks
  from Qdrant as from NumPy (parity 20/20 on both collections), copying the vectors without re-embedding ($0).
- **Search effort: hnsw_ef = 256.** With Qdrant's default effort, HNSW missed the true top-2 for g019 on the
  baseline collection (parity 19/20; exact search matched NumPy). That is HNSW's recall-for-speed trade-off,
  observed on our corpus: g019 is out of scope, so its scores are low and close together. `hnsw_ef = 256`
  restores 20/20 on both collections at the same ~106 ms median query time (the network dominates).
- **Distance: cosine.** Robust even if a future embedder returns unnormalised vectors (the W7 Day 2 "silent bug":
  dot product promoted a vector scaled 3× although its meaning hadn't changed).

## 5. Alternatives rejected

| Alternative | Why not |
|---|---|
| text-embedding-3-large | No measurable gain (+0.13 within 0.20–0.25 noise); 6.5× embedding price; 2× storage |
| Local all-MiniLM-L6-v2 | Worse: page hit 11–12/18, accuracy 2.00–2.35, fewer supported answers. Its real advantage, privacy (nothing leaves the machine), is not required for a public corpus. Revisit if the corpus ever holds confidential documents |
| Fixed 500/50 window | Kept as the reference; sentence-aware finds the cited page more often at no cost |
| FAISS | A library, not a service: no persistence or filtering of its own |
| Chroma | Workable; smaller ecosystem and less proven at scale; the course and W8 build on Qdrant |
| pgvector | Only attractive if Postgres were already in the stack; it isn't |
| Qdrant exact search | Would also give 20/20 at this size, but stops scaling; hnsw_ef = 256 keeps HNSW and full recall on our golden set |

## 6. Consequences

- **Positive:** vectors persist outside the app (no reload at start-up); retrieval scales past what a NumPy
  matrix in RAM can hold; chunk metadata is payload, ready for W8's filters; the W6 backend remains for
  comparison.
- **Negative:** a network hop per query (~106 ms median to Qdrant Cloud); a third-party service and an API key to
  manage; the free tier can be paused when idle.
- **Unchanged:** the API contract (ADR 0002, schema v1), prompt v2, the judge's rubric, the golden set.

## 7. Open questions (for W8–W12)

1. g008 (wrong document) fails in every configuration: will W8 metadata filters or W9 hybrid search fix it?
2. Is 0.20–0.25 accuracy noise too large to decide future changes? More golden questions, or repeated runs per
   change, may be needed (ties to DR #1's "fresh human-scored examples").
3. Does sentence-aware's lower fully-supported count (9/17 vs 11/17, one run) hold up? Re-measure in W8.
4. When the corpus grows, re-check the hnsw_ef setting and whether quantization is worth it.

## 8. M2 lock: the shipped retrieval architecture (W12)

### 8.1 What ships

| Layer | Shipped at M2 | Decided |
|---|---|---|
| Chunking | **sentence-aware, ≤ 500 characters, whole sentences, no overlap** ("sentence-meta"): each chunk keeps source, page span, section_path, publisher, year, and is PII-scrubbed before embedding | W7 (chunker), W8 (metadata, PII) |
| Embedding | **text-embedding-3-small**, 1,536 dims; the question is embedded once and reused for the cache and retrieval | W7 |
| Vector store | **Qdrant Cloud**, collection **`capstone_chunks_v2`**, 5,230 live chunks; cosine, HNSW, hnsw_ef = 256; payload indexes on source, publisher, doc_type, year … | W7 (Qdrant), W8 (v2) |
| Retrieval | **dense, top-k = 3**; BM25, hybrid (RRF) and cross-encoder modes built and selectable (`PIPELINE_RETRIEVAL`), not default | W9, W12 |
| Citations | the answer cites chunk ids; ids not among the retrieved passages are dropped; every passage carries source + pages | W6, W7 (inline in the stream) |
| Cache | semantic cache in front of retrieval: cosine ≥ 0.95 **and** the same identifiers (e.g. FSM-N05 vs N06) | W10 |
| Lifecycle | soft delete (`deleted_at` tombstones, filtered in every search); update = embed → insert (all or nothing) → tombstone old → clear cache | W10, DR #2 fix |

Measured on the 20-question golden set (wk12 snapshot): retrieval hit@3 15/18 (0.83), task success 8/20,
RAGAS faithfulness 0.66–0.69, $0.00017 per cold query, p50 2.75–3.08 s / p95 3.3–3.5 s; on a cache hit
$0.0000004 and 0.24 s.

### 8.2 Retrieval approach: why dense, k = 3

Every option below was given a "switch only if it helps" rule before it was measured.

| Option | Result | Decision |
|---|---|---|
| Hybrid (BM25 + dense, RRF k = 60) + cross-encoder rerank (W9) | P@3 15/18 = dense; P@5 15 vs 17; MRR 0.680 vs 0.778; judge 2.45 vs 2.50; g001 right → wrong | rejected: no gain, +77 ms retrieval and a PyTorch dependency |
| HyDE query rewrite (W9 stretch) | unstable across runs; worse on g008 | rejected |
| Structure-aware (heading-split) chunks (W8) | doc 16/18, page 13/18, accuracy 2.20 vs 2.70 | rejected |
| k = 5 (W12) | task success 0.475 (+0.075; the rule needed +0.10); context recall +0.19; cost +24 %; fixed g011 and g006, broke g001. Paired per question: 4 gained, 2 lost, sign test p = 0.69 | rejected: inside the noise |

Why hybrid didn't help here: the corpus is 15 regulator publications with consistent vocabulary, so dense
already finds the right document (doc hit 17/18 in every W7 configuration); BM25 mostly added chunks that
*mention* a term rather than answer it. The W12 debugging found the remaining misses are a chunking problem
(lists split from their lead-in, g011) and a ranking problem (look-alike chunks outrank the right one, g001),
neither of which BM25 or a larger k fixes cleanly.

### 8.3 Trade-offs accepted

- **Quality vs cost and speed:** dense k = 3 is the cheapest and fastest option that no alternative beat
  beyond the ±0.25 judge noise. k = 5 bought recall for +24 % cost and broke a question that worked.
- **Managed service vs self-contained:** Qdrant Cloud adds a ~106 ms network hop, an API key and a free tier
  that pauses when idle, for persistence, filters and HNSW. The NumPy index stays as the offline reference.
- **Cache freshness vs speed:** 0.95 + the identifier guard misses some true paraphrases to avoid serving a
  look-alike question's answer; any KB change clears the whole cache.
- **Soft delete vs storage:** tombstoned chunks stay in the collection (reversible updates, audit), so the
  collection grows with every update.
- **Small golden set:** 18 answerable questions make one question ≈ 5.6 points; decisions use pre-set rules
  and paired comparisons, and a holdout set is planned before claiming improvements (ADR 0001 §19).

### 8.4 Next (Phase 3)

Keep a list with its lead-in (neighbour-chunk expansion) for g011-type misses; re-test reranking on the
look-alike failures (g001); chunk-level relevance labels; an unseen holdout set with targets set first.

## 9. Change log

| Date | Version | Change |
|---|---|---|
| 2026-11-14 | Draft | W7: embedder × chunker grid, Qdrant migration, decisions above |
| 2026-11-14 | Draft (+W8) | Chunker re-tested against structure-aware (heading-split) chunking: rejected (doc 16/18, page 13/18, accuracy 2.20 vs 2.70). Sentence-aware kept; chunks now carry section, publisher, year and PII metadata in `capstone_chunks_v2` (ADR 0001 §14). Open question 3: sentence-aware's fully-supported count re-measured at 9/16 (W8), consistent with the W7 run |
| 2026-11-15 | Draft (+W9) | Hybrid (BM25 + dense, RRF k = 60) and cross-encoder reranking measured: no gain (P@3 15/18 = dense; MRR 0.680 vs 0.778). Dense stays the default retrieval; other modes selectable via PIPELINE_RETRIEVAL (ADR 0001 §15) |
| 2026-12-20 | **Accepted (M2)** | §8 added: shipped architecture, retrieval approach (W9 hybrid/rerank, W8 heading chunks, W12 k = 5 all measured and rejected), trade-offs, Phase 3 next steps. §2 relabelled as the W7 decision |
