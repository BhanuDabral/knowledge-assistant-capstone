# Capstone Milestone 2 — where each deliverable is

**Bhanu Dabral** · Enterprise Knowledge Assistant, scoped to Singapore AI & data governance (15 public IMDA, PDPC
and MAS publications) · Phase 2, W6–W12

The system was built week by week, so some code lives under the names each week's lab used. Every file the brief
names exists at its path; where the code lives elsewhere, the named file re-exports it (same objects, not copies)
and `tests/test_m2_layout.py` checks that it does.

## Deliverables

| # | Brief | File(s) | What is there | Tests |
|---|---|---|---|---|
| 1 | Naive RAG service | `src/rag/naive_rag.py` | `ask_rag()` → retrieve top-k → passages in the prompt → tool-calling answer; `answer.sources` = cited chunk ids (invented ids dropped); `hits` = passages with source + pages. `ask_rag` is the brief's name for `rag_answer`, which the API and eval call | `tests/test_rag.py`, `tests/test_m2_layout.py` |
| 2 | Chunking | `src/rag/chunker.py` | sentence-aware (shipped), fixed 500/50 window (reference), W8 section-aware chunkers; configurable size; chunk_id, source, page span, section metadata | `tests/test_rag.py`, `tests/test_ingest.py` |
| 3 | Embeddings | `src/rag/embeddings.py` | OpenAI text-embedding-3-small (shipped) / 3-large; fallback: local MiniLM ($0, offline) or the hashed fake embedder (tests), chosen per index and checked at query time; cost per call | `tests/test_rag.py`, `tests/test_cost.py` |
| 4 | Vector store | `src/rag/store.py` → `src/rag/qdrant_store.py` | indexing, metadata filters (payload indexes), cosine similarity search, source fields on every hit, tombstones | `tests/test_qdrant_store.py`, `tests/test_tombstones.py` |
| 5 | Hybrid retrieval + re-ranking | `src/rag/retriever.py` → `src/rag/retrieval.py` | BM25, dense, hybrid (RRF k = 60), cross-encoder rerank, top-k; mode by `PIPELINE_RETRIEVAL` | `tests/test_retrieval.py` |
| 6 | Cache + KB lifecycle | `src/rag/cache.py`; `scripts/kb_add.py`, `kb_update.py`, `kb_delete.py` → `scripts/update_document.py` | semantic cache (0.95 + identifier guard), cleared on every KB change; add / update (insert-then-tombstone) / soft delete / history / restore; `docs/kb-changelog.md`; runbook `docs/runbooks/document_update.md` | `tests/test_cache.py`, `tests/test_tombstones.py` |
| 7 | LLM-as-judge | `src/eval/judge.py`, `scripts/run_rag_eval.py`; RAGAS: `src/eval/ragas_metrics.py`, `scripts/run_ragas_eval.py` | see the metric map below; golden-set runs stored in `data/answers.db`; regression gate `eval/` | `tests/test_judge.py`, `tests/test_rag_eval.py`, `eval/` |
| 8 | KPI dashboard | `docs/kpi/wk6-snapshot.md` … `wk12-snapshot.md` | the 6 required KPIs every week, with method, trend, observations, decisions; W6→W12 trajectory in wk12 | — |
| 9 | ADR 0003 | `docs/adr/0003-retrieval-architecture.md` | context, decisions, chunking, embedding, vector DB, retrieval approach (§8.2), alternatives, trade-offs (§8.3) | — |
| 10 | DR #2 one-pager | `DR2_OnePager.pdf` (source `docs/dr/dr2-onepager.md`, 486 words) | built, decisions, KPI movement, trade-offs, what I'd do differently. The long-form review record is `docs/dr/dr2-summary.md` + ADR 0001 §19 | — |

ADR 0001 (framing, KPIs, DR #1 and DR #2 defences) and ADR 0002 (API contract) are in `docs/adr/`.

## Judge metrics (deliverable 7)

| Brief | Measured by |
|---|---|
| Faithfulness | RAGAS faithfulness (claims supported by the retrieved passages); W5 judge groundedness (1–4); W6 citation-support check |
| Relevance | RAGAS answer relevancy; RAGAS context precision for the passages |
| Completeness | W5 judge accuracy (1–4), defined in the rubric as "correct **and complete** compared with the ideal answer"; RAGAS context recall for the passages |
| Aggregate | task success = accuracy ≥ 3 AND groundedness ≥ 3 (KPI 1); per-run means and gate thresholds in `eval/thresholds.json` |

## Where this differs from the brief, and why

| Brief | Here | Why |
|---|---|---|
| Chroma | Qdrant Cloud (`capstone_chunks_v2`) | W7 decision, ADR 0003 §4–5: persistence as a service, payload filters, HNSW; the course labs (W8–W10) build on Qdrant. Chroma considered and rejected there |
| Golden set 8 easy / 8 medium / 4 hard | 14 happy / 4 harder / 2 edge (20) | set in Milestone 1 and used unchanged W5–W12, so every week is comparable; changing it now would break the trend. Edge cases: g019, g020 (out of corpus) |
| Hybrid retrieval as the method | dense top-3 shipped; hybrid + rerank built and selectable | measured in W9 with a rule set beforehand: no gain on this corpus (ADR 0003 §8.2) |
| Three kb scripts | three thin scripts over one update script | one code path for add / replace / delete keeps the consistency rules in one place |

## Human review

Blind task-success grading of all 20 answers (W6, `docs/kpi/wk6-task-success.csv`); blind scoring of 10 answers to
calibrate the judge (`docs/judge-calibration.md`: within-1 agreement 29/30, rubric v2 sharpened from it); PII audit
of 10 random chunks (`docs/wk8-pii-audit.md`); hand adjudication of a refusal label (`eval/decline_overrides.json`)
and a 4/4 hand check of prompt v3.1's refusals (ADR 0001 §19).

## Run it

```bash
pip install -r requirements.txt            # + requirements-ingest.txt for the kb scripts
python -m pytest -q                        # 226 offline tests + 27 eval-gate tests, no API key needed
cp .env.example .env                       # add OPENAI_API_KEY, QDRANT_URL, QDRANT_API_KEY for the live system
uvicorn api.main:app --port 8000           # API; then in a second terminal: streamlit run ui/app.py
python scripts/m2_check.py                 # M2 readiness checks
```

The corpus PDFs are public but not included (official URLs in `data/corpus/SOURCES.md`). No keys are included.
