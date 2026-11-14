# KPI Snapshot — Week 8 — Ingestion pipeline, metadata and PII

> Drafted by Claude Code from the run results — review and reword the analysis before relying on it.
> Numbers from `scripts/compute_kpis.py` over `data/answers.db` (`rag_runs`, `eval_runs`). Decisions: ADR 0001 §14.

**Date:** 14/11/2026 · **Run:** `wk8-qdrant` · **Store:** Qdrant Cloud, `capstone_chunks_v2` (5,230 points, 1,536 dims,
cosine, HNSW, hnsw_ef = 256, 6 payload indexes) · **Pipeline:** PyMuPDF + heading detection → sentence-aware chunks
(≤ 500 characters) labelled with their section → PII scrubbed (regex + Presidio `en_core_web_sm` + audit rules) →
metadata → text-embedding-3-small · top-3 · gpt-4o-mini + prompt v2 · judge rubric v2 (unchanged)

## The locked 8-row snapshot

| KPI                     | W8 (`wk8-qdrant`)          | W7 (`wk7-qdrant`)        | How measured                                    | Notes |
|-------------------------|----------------------------|--------------------------|-------------------------------------------------|-------|
| Task success rate       | not re-graded              | not re-graded            | Blind eyeball (W6 only)                          | Re-grade at the next human review |
| Grounded response rate  | 9 / 18 (7 partial)         | 10 / 17 (5 partial)      | gpt-4o: answer vs its own passages              | Within noise |
| Retrieval hit rate      | **17 / 18** doc · **15 / 18** page | 17 / 18 · 15 / 18 | Expected source in top-3                        | Unchanged: same chunks as W7 |
| Cost / query            | **$0.000164**              | $0.000165                | Chat + query embedding                          | Same models |
| Latency p50 / p95       | 3.28 s / 5.18 s            | 3.13 s / 3.91 s          | Per question, in-process                         | p95 = one slow answer (g011, 5.5 s) |
| Tool / function success | N/A                        | N/A                      | not applicable yet (W11+)                       | |
| Escalation rate         | N/A                        | N/A                      | not applicable yet (W13+)                       | |
| Stakeholder NPS         | N/A                        | N/A                      | not applicable yet                              | |

Answer accuracy (judge, 1–4): **2.50** on Qdrant (the same chunks on NumPy, `wk8-sentence-meta`: 2.70; W7: 2.70).
Refusals: 2/2 correct, **0/18 unnecessary** (W7: 1/18). The /ask stream path (`wk8-qdrant-stream`): accuracy 2.35
(W7 2.25), passage named in 16/20 answers (W7 16/20), 2/18 unnecessary refusals.

## The Growth Guide's headline table

| Metric | W7 (`capstone_chunks`) | W8 (`capstone_chunks_v2`) | Delta |
|---|---|---|---|
| Cost per query | $0.000165 | $0.000164 | ~0 (same models) |
| Latency p50 | 3.13 s | 3.28 s | +0.15 s (run-to-run variation; same Qdrant hop) |
| Retrieval hit rate (doc · page) | 17/18 · 15/18 | 17/18 · 15/18 | **0**: the guide expected "+Y pp (better chunks)"; see below |
| Grounded response rate | 10/17 | 9/18 | within noise |
| PII items scrubbed | 0 | **761 flags in 371 chunks** | new capability |

## The chunker experiment (structure-aware vs sentence-aware)

| Chunker | Chunks | Doc hit | Page hit | Accuracy | Fully supported | Unneeded refusals | Cost / q |
|---|---|---|---|---|---|---|---|
| W7 sentence-aware (`wk7-small-sentence`, NumPy) | 5,228 | 17/18 | 15/18 | 2.55 | 9/17 | 1/18 | $0.00017 |
| **W8 sentence-meta** (`wk8-sentence-meta`, NumPy) | 5,230 | 17/18 | 15/18 | **2.70** | 9/16 | 2/18 | $0.00017 |
| W8 heading-split (`wk8-heading`, NumPy) | 5,318 | **16/18** | **13/18** | **2.20** | 10/17 | 1/18 | $0.00017 |

**Reading it:**
- **Structure-aware chunking lost on this corpus.** Cutting at detected headings broke the FEAT Principles' pages
  4–5 into short pieces (149 and 229 characters); the Veritas documents, which quote FEAT, then outranked the source
  (g001: document miss). g009 moved to the PDPA's detailed offences section (p. 156–157), which does answer the
  question but isn't the golden page. Retrieval is deterministic, so −1 document and −2 pages are real; accuracy
  −0.5 is beyond the ±0.25 noise. The course calls structure-aware "the biggest single quality lift" for documents
  with headings; these PDFs have no headings in the file, only fonts we guess from.
- **Sentence-meta keeps W7's retrieval exactly** (same chunks, same hits) and adds the metadata and the scrubbing.
  That is why the hit rate did not move: W8 changed what each chunk carries, not which chunk is found.
- **PII scrubbing did not cost retrieval**: identical hits with 371 chunks scrubbed.

## Metadata filters (ready for W9)

Payload indexes on `source`, `publisher`, `doc_type`, `language`, `year`, `has_pii` (Qdrant Cloud refuses filters
without them). For "What are the principles for fair and ethical use of AI?": no filter → MindForge (MAS, 2026)
p. 150; `publisher = PDPC` → the PDPC AI-recommendation guidelines p. 16–18; `publisher = MAS AND year ≤ 2018` →
**FEAT Principles p. 6**, the page g001 needs and no unfiltered query returned.

## PII

761 flags (757 PERSON, 3 EMAIL, 1 PHONE) in 371 of 5,230 chunks (7.1%); 0 residual emails, phones or NRICs in the
scrubbed text; 10-chunk audit clean after one fix. Details: `docs/wk8-pii-audit.md`.

## Activity — PII stress test

Stress test surfaced 19 planted items the default scrubber missed or only partly caught (obfuscated emails, spelled
and spaced phone numbers, organisation-specific IDs, addresses, a masked card); fixes for the generic formats took it
from 5/24 to 11/24 caught with the project-code distractor kept, and two further fixes were measured on the real
corpus and declined. Findings logged in `docs/adr/pii_stress_test_findings.md`.

## Top 3 observations

1. **Measure before adopting the course's default.** Structure-aware chunking, recommended as the biggest lift,
   lost a document and two pages here; the measured choice kept W7's chunks and added metadata.
2. **PII tooling needs corpus-specific tuning in both directions.** Defaults would have erased the answers'
   key words; the small model also tagged "Gen AI" and "Handbook" as people (19% of chunks) until the audit's rules.
3. **Metadata is the lever for the stubborn failures.** A publisher + year filter reaches g001's source page; W9's
   filtered retrieval can use that.

## Method and reproducibility

```bash
python scripts/ingest_corpus.py --chunker sentence-meta --out data/index/v2-sentence-meta   # also --chunker heading
python scripts/run_rag_eval.py --label wk8-sentence-meta --condition rag --index data/index/v2-sentence-meta
python scripts/run_rag_eval.py --label wk8-heading --condition rag --index data/index/v2-heading
python scripts/ingest_corpus.py --chunker sentence-meta --out data/index/v2-sentence-meta --collection capstone_chunks_v2 --recreate
python scripts/migrate_to_qdrant.py --index data/index/v2-sentence-meta --collection capstone_chunks_v2   # parity 20/20
python scripts/run_rag_eval.py --label wk8-qdrant --condition rag --index qdrant:capstone_chunks_v2
python scripts/run_rag_eval.py --label wk8-qdrant-stream --condition rag-stream --index qdrant:capstone_chunks_v2
python scripts/compute_kpis.py --label wk7-qdrant --label wk8-qdrant
```

The `wk8-sentence-meta` eval was run on the first build (kept as `data/index/v2-sentence-meta-r1`). The final build
adds the audit's glossary-word fix: 8 chunks changed text (PII flags 769 → 761), and the top-3 for all 20 golden
questions is identical between the two builds; the final build vs Qdrant: parity 20/20. **Spend for Week 8:** about $0.57 (embeddings
$0.023 for three builds; four evals $0.45; one eval stopped after it hung on a stalled API call, ~$0.09, its rows
deleted and re-run; notebooks ~$0.002).
