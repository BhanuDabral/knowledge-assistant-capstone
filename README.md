# Capstone — Knowledge Assistant

A 30-week build of a Q&A assistant over a small document corpus, completed as part of
the *Agentic AI & RAG Engineering* programme.

## Corpus

Thematic Summary of Singapore AI & Data Governance Frameworks. Source: IMDA, MAS

## Structure

- `src/` — application code
  - `src/hello_llm.py` — Week 1 single LLM call
  - `src/pipeline/` — Week 2 async batch pipeline (settings, logging, pipeline, store, query)
  - `src/rag/` — Week 6 naive RAG (chunk, embed, index, retrieve, grounded prompt); Week 7 Qdrant store (`qdrant_store.py`)
  - `src/ingest/` — Week 8 ingestion pipeline (PDF parsing + headings, chunkers, PII scrubbing, metadata)
  - `src/rag/retrieval.py` — Week 9 retrieval modes (BM25, hybrid RRF, cross-encoder rerank); `query_rewrite.py` (HyDE trial)
  - `src/eval/` — Week 5–6 evaluation (golden set, judge, pairwise, RAG measures)
- `data/questions.csv` — the 20 Week 2 lab questions (the course's lab-package set)
- `data/capstone_questions.csv` — the 20 capstone questions, each with its proposed source document (and page where confirmed)
- `data/corpus/SOURCES.md` — the 15-document IMDA / PDPC / MAS corpus with official URLs (PDFs kept locally in the gitignored `data/corpus/raw/`)
- `logs/pipeline.log` — JSON log, one record per event
- `results.json` / `results.db` — latest run artefact / every run in SQLite
- `docs/adr/` — Architecture Decision Records (one per major design choice)
- `docs/runs/` — saved LLM outputs for evidence and reference
- `docs/kpi/` — weekly KPI snapshots (from Week 6)
- `data/index/` — the RAG index (gitignored build artefact: `python scripts/build_index.py`)

## Setup

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then add your OPENAI_API_KEY
```

Run everything from the repo root so `load_dotenv()` picks up `.env`.

## Week 1

- [x] Set up repo + secrets discipline
- [x] Build `hello_llm.py` (Lab Step 2)
- [x] Write ADR v1 (Lab Step 3)
- [x] System-prompt voice activity (`docs/runs/week1-activity.md`)

## Week 2 — Async batch pipeline

Run from the repo root (with `.venv` active):

```bash
python -m src.pipeline.pipeline              # all 20 questions (real API by default)
python -m src.pipeline.pipeline --limit 3    # only the first 3 questions
python -m src.pipeline.pipeline --questions data/capstone_questions.csv   # another question CSV
python -m src.pipeline.query_results --runs  # list saved runs
python -m src.pipeline.query_results RAG     # search saved answers
```

- [x] `src/pipeline/` package with typed `Settings` + JSON logger (Lab Step 1)
- [x] `pipeline.py` built from the starter: `ask_llm`, retry with backoff, `gather`, JSON logs (Lab Step 2)
- [x] CSV input, batches of 5, `RunSummary`, `results.json`, real OpenAI API (Lab Step 3)
- [x] SQLite persistence (`runs` + `answers`) and query script (Lab Step 4)
- [x] `--limit N` flag built with a coding assistant, verification in `docs/lab2-assistant-notes.md` (Lab Step 5)
- [x] `as_completed` vs `gather` activity (`docs/runs/week2-activity.md`)
- [x] Capstone baseline: the 20 capstone questions answered **without retrieval**, the "before RAG" reference; 7 graded against source pages, 2 correct / 3 partial / 2 wrong (`docs/runs/w2-capstone-baseline.md`)

**How Week 2 relates to the capstone:** the pipeline is the engine, not yet the knowledge assistant. It asks the LLM directly; the IMDA/MAS corpus is chunked in W7 and retrieved from in W11, and the baseline above is what those weeks get compared against.

## Week 3 — API, UI and tests

Run from the repo root with `.venv` active (two terminals):

```bash
uvicorn api.main:app --port 8000                                   # terminal 1: the API (docs at http://localhost:8000/docs)
streamlit run ui/app.py --server.port 8501 --server.address localhost   # terminal 2: the UI at http://localhost:8501
pytest                                                             # 4 mocked tests, no API calls
python scripts/stress_test.py --requests 40 --concurrent 3         # stress replay (real API calls); raw results saved to docs/runs/latency/
```

- [x] `api/main.py`: `/ask` (streaming), `/ask_batched`, `/health`, plus `/metrics` (W3 activity)
- [x] `ui/app.py`: Streamlit UI streaming from `/ask`
- [x] `tests/`: 4 mocked unit tests (`PIPELINE_USE_FAKE=1` set in `tests/conftest.py`)
- [x] `docs/wk3-stress-notes.md`: 4 stress findings plus known limits
- [x] `docs/adr/0002-api-contract.md`: v1 contract locked (3 open items for review)
- [x] `docs/runs/week3-activity.md`: `/metrics` activity

`PIPELINE_USE_FAKE=1` switches the pipeline to the fake LLM (no API cost); unset, it uses the real OpenAI API.

## Week 4 — LLM foundations + model landscape

Same `/ask`, `/ask_batched`, `/health` contract; richer insides.

```bash
python scripts/migrate_store.py data/answers.db                    # create / upgrade the W4 answers table (safe to rerun)
python scripts/compare_models.py                                   # 10 lab questions: gpt-4o-mini vs gpt-4o (real API)
python scripts/compare_models.py --questions data/capstone_questions.csv --db data/answers_capstone.db
python scripts/compare_models.py --models llama3.2:3b              # local model (needs `ollama serve` running)
pytest                                                             # 33 tests, offline
```

- [x] Step 1: tool-calling `ask_llm` (`src/pipeline/llm.py`) → `Answer` + `confidence`, `sources`, `schema_version="v1"` (`src/pipeline/models.py`)
- [x] Step 2: real LLM streaming on `/ask`; real `cost_usd` from `response.usage` (`src/pipeline/cost.py`); answers saved to `data/answers.db` (`src/pipeline/answer_store.py`); tiktoken guard (over 2,000 tokens → 422)
- [x] Step 3: gpt-4o-mini vs gpt-4o: 20.4× cost gap on the lab set (`docs/lab4-model-comparison.md`)
- [x] Step 4: ADR 0002 extended: schema versioning rule, ≤ $0.01/answer budget, gpt-4o-mini as default
- [x] Activity: Ollama `llama3.2:3b` as a third, $0 model (`docs/lab4-ollama-activity.md`)

Course-reference fixes made here: Settings gained `openai_api_key` (masked), `max_retries`, `retry_delay_s` (the reference real-API path crashed without them); the comparison script reads `question`/`text` columns and labels fake runs; two comma rows in the lab CSV are quoted.


## Week 5 — Prompting + eval literacy + M1 (DR #1)

Contract unchanged; new: a golden set, an LLM judge, pairwise and Critic-Creator, and the M1 documents.

```bash
python -c "from src.eval.golden import validate_golden_set; print(validate_golden_set('data/golden_set.jsonl')['coverage'])"
uvicorn api.main:app --port 8000                                   # terminal 1 (run_eval calls /ask_batched)
python scripts/run_eval.py --label eval-run-002                    # terminal 2: judge gpt-4o over 20 entries (~$0.07)
python scripts/run_pairwise.py                                     # prompt v1 vs v2, both orders (~$0.09)
python scripts/run_critic_creator.py --golden-id g015              # Critic-Creator trace (~$0.02)
python scripts/compute_calibration.py --calibration-file docs/judge-calibration.md --db data/answers.db --label eval-run-001
PIPELINE_SYSTEM_PROMPT_FILE=data/prompt-v2.txt uvicorn api.main:app --port 8000   # serve with the v2 system prompt
pytest                                                             # 83 tests, offline
```

- [x] Step 0: `eval_runs` table in `data/answers.db` (`src/pipeline/answer_store.py`)
- [x] Step 1: Stakeholder Map (`docs/adr/0001-stakeholder-map.md`, draft with [YOU] markers)
- [x] Step 2: 20-entry golden set, 14 / 4 / 2, ideal answers cited to source pages (`data/golden_set.jsonl`, `docs/golden-set-notes.md`)
- [x] Step 3: judge (`src/eval/judge.py`) → eval-run-001: accuracy 1.65, groundedness 1.70, format 3.40 — no retrieval yet (`docs/eval-run-001.md`)
- [x] Step 4: pairwise v1 vs v2 (one refusal rule): v2 8, v1 1, tie 4, ambiguous 7 (`docs/prompt-pairwise-001.md`)
- [x] Step 5: Critic-Creator on g015: flat 2.33 over 3 rounds (`docs/critic-creator-trace.md`)
- [x] Step 6: ADR 0001 v1 (Locked) + DR #1 1-pager (`docs/dr/`)
- [x] Take-home A: blind calibration — exact 50% → 57%, within-1 97% → 100% after rubric v2 (`docs/judge-calibration.md`)
- [x] eval-run-002 with rubric v2 + corrected ideal answers: accuracy 1.40 — no-prompt reference (`docs/eval-run-002.md`; re-judge with `--rejudge`)
- [x] Prompt v2 shipped (`PIPELINE_SYSTEM_PROMPT_FILE` in `.env`); eval-run-003: accuracy 1.65, groundedness 1.95 — **the W6 comparison point** (`docs/eval-run-003.md`)
- [x] DR #1 feedback recorded (18/20): ADR 0001 §4, §9, §10, §11; latency re-measured with raw results kept (`docs/runs/latency/`)

The W5 code bundle was not available, so `src/eval/*` and the three run scripts were written from the lab guide's spec. The course's `compute_calibration.py` was fixed (it compared the judge with itself).

## Week 6 — Naive RAG from scratch

Retrieval inside the same contract: `/ask` and `/ask_batched` now answer from the top-3 chunks of the 15-document
corpus (sliding window 500/50, `text-embedding-3-small`, cosine). Schema v1, prompt v2 and the tool-calling
`Answer` are unchanged; `sources` holds the cited chunk ids.

```bash
python scripts/build_index.py                                       # once: 4,428 chunks → data/index/medium.{npy,json} (~30 s, ~$0.01)
# .env: PIPELINE_RAG_INDEX=data/index/medium  (unset = no retrieval, W5 behaviour)
uvicorn api.main:app --port 8000                                    # terminal 1: logs "retrieval on: 4428 chunks"
streamlit run ui/app.py --server.port 8501 --server.address localhost   # terminal 2: answers end with the passages used
python scripts/run_rag_eval.py --label wk6-rag-medium --condition rag --index data/index/medium   # ~2.5 min, ~$0.10
python scripts/compute_kpis.py --label wk6-rag-medium --label wk6-oracle
pytest                                                              # 107 tests then; 119 since W7
```

- [x] Track A notebooks run (Day 1 build, Day 2 knobs + failures): in the course folder, not this repo
- [x] Step 1: `src/rag/naive_rag.py` + `scripts/build_index.py`; PDFs read with pypdf, chunks keep their pages; index as `.npy` + `.json`
- [x] Step 2: 20 golden questions through RAG (`scripts/run_rag_eval.py`, `rag_runs` table); eyeball task success 9 Y + 8 Partial + 3 N (`docs/kpi/wk6-task-success.csv`); judge agrees 15/20
- [x] Step 3: `docs/kpi/wk6-snapshot.md`: hit rate 17/18, accuracy 2.55 (from 1.65), cost $0.00018, p95 3.52 s
- [x] Step 4: ADR 0001 section 12 (W6 decision, baseline KPIs, top 3 limits)
- [x] DR #1 controls: no-retrieval × 3 (noise ±0.1) and oracle evidence (ceiling 3.25); citation support, retrieval success, correct and unnecessary refusals
- [x] Activity A: chunk sweep 300/30 · 500/50 · 800/80, identical document hit rate; 300/30 best on page hit, carried into W7
- [x] Both API paths measured: `/ask` stream (the UI) as `rag-stream`: accuracy 2.45 vs 2.55, unnecessary refusals 3/18 vs 1/18
- [ ] Activity B (local embeddings): skipped by choice, see the snapshot

The W6 bundle had no `run_rag_eval.py` or `compute_kpis.py`, so both were written for this repo. The Growth
Guide's code read only `.md`/`.txt` and stored the index as one JSON file (100+ MB for this corpus); both were
changed for the PDF corpus.

## Week 7 — Embeddings, vector databases + experiments

Same app and contract; a stronger retrieval layer. Chosen from a measured grid (ADR 0003): **text-embedding-3-small
+ sentence-aware chunker, stored in Qdrant Cloud** (`capstone_chunks`, cosine, HNSW, hnsw_ef = 256).

```bash
# .env: QDRANT_URL=https://<cluster>.cloud.qdrant.io:6333 and QDRANT_API_KEY=... (free tier at cloud.qdrant.io)
python scripts/build_index.py --chunker sentence --out data/index/small-sentence           # ~36 s, ~$0.008
python scripts/migrate_to_qdrant.py --index data/index/small-sentence --collection capstone_chunks   # copy + parity check
# .env: PIPELINE_RAG_INDEX=qdrant:capstone_chunks   (W6 NumPy index: data/index/medium)
uvicorn api.main:app --port 8000                                    # logs "retrieval on: 5228 chunks from qdrant:capstone_chunks (qdrant)"
streamlit run ui/app.py --server.port 8501 --server.address localhost
python scripts/run_rag_eval.py --label my-run --condition rag --index qdrant:capstone_chunks
pip install -r requirements-local.txt                               # optional: local:minilm embeddings (PyTorch, ~1 GB)
pytest                                                              # 119 tests, offline (Qdrant in-memory mode)
```

- [x] Track A notebooks (Day 1 embedding space, Day 2 Qdrant tour) run against Qdrant Cloud: in the course folder
- [x] `build_index.py --model` (3-small, 3-large, local:minilm) and `--chunker` (fixed, sentence); queries use the index's own model
- [x] Grid: 3 embedders × 2 chunkers, plus repeats: document hit 17/18 everywhere; sentence-aware page hit 15/18; noise ±0.2–0.25 (`docs/kpi/wk7-snapshot.md`)
- [x] Qdrant: `src/rag/qdrant_store.py`, `scripts/migrate_to_qdrant.py`; parity 20/20 on both collections; API on Qdrant
- [x] HNSW recall: default search missed g019's top-2 (19/20); hnsw_ef = 256 restores 20/20 at the same latency
- [x] Inline citations on the `/ask` stream: passages named in 15–16/20 answers (was 10/20)
- [x] ADR 0003 (retrieval architecture, draft) + ADR 0001 §13; KPI snapshot `docs/kpi/wk7-snapshot.md`
- [x] Practice activity (local embeddings): done as two grid cells; worse on this corpus

The W7 deck and the lab guide describe different weeks (an embedder × chunker grid with ADR 0003 vs a Qdrant
migration); both were done. `qdrant-client` is in `requirements.txt`; `sentence-transformers` is optional.

## Week 8 — Document ingestion + PII awareness

The corpus is re-ingested through a pipeline: **parse (PyMuPDF, headings from font sizes) → scanned-PDF check →
chunk → scrub PII (regex + Presidio + audit) → metadata → embed → `capstone_chunks_v2`**. The default switched to
v2 after it matched W7 on retrieval (document 17/18, page 15/18) with accuracy inside the noise.

```bash
pip install -r requirements-ingest.txt && python -m spacy download en_core_web_sm   # PyMuPDF + Presidio (~150 MB)
python scripts/ingest_corpus.py --chunker sentence-meta --dry-run                   # parse, chunk, scrub only: $0
python scripts/ingest_corpus.py --chunker sentence-meta --out data/index/v2-sentence-meta --collection capstone_chunks_v2 --recreate   # ~70 s, ~$0.008
python scripts/migrate_to_qdrant.py --index data/index/v2-sentence-meta --collection capstone_chunks_v2   # parity check
# .env: PIPELINE_RAG_INDEX=qdrant:capstone_chunks_v2   (rollback: qdrant:capstone_chunks)
uvicorn api.main:app --port 8000                     # logs "retrieval on: 5230 chunks from qdrant:capstone_chunks_v2 (qdrant)"
streamlit run ui/app.py --server.port 8501 --server.address localhost
python scripts/pii_stress_test.py                    # the activity: scrubber vs the adversarial memo
pytest                                               # 142 tests, offline
```

- [x] Track A notebooks (Day 1 parsing + chunking, Day 2 metadata + PII + mini-pipeline) run end to end: in the course folder
- [x] `src/ingest/`: parser with heading detection (no PDF has bookmarks), `sentence-meta` and `heading` chunkers, PII scrubber, pipeline
- [x] Both chunkers measured: heading-split lost a document and two pages (accuracy 2.20); sentence-meta kept W7's retrieval (2.70)
- [x] Narrow PII policy (people, emails, phones, IBAN, cards, NRIC; not places/organisations/dates); audit cut false PERSON flags 1,704 → 757
- [x] `capstone_chunks_v2`: 5,230 points, metadata payload (section, publisher, year, version, PII flags) + payload indexes; parity 20/20
- [x] Metadata filters on both backends (`index.search(vec, k, filters={"publisher": "MAS", "year": {"lte": 2018}})`), ready for W9
- [x] `docs/wk8-pii-audit.md` (10 random chunks + residual scan), `docs/kpi/wk8-snapshot.md`, ADR 0001 §14, ADR 0003 change log
- [x] Practice activity (PII stress test): 5/24 → 11/24 caught; two fixes measured and declined (`docs/adr/pii_stress_test_findings.md`)

The Growth Guide's code assumes mixed PDF/HTML/DOCX files and other module names; it was adapted, not pasted
(HTML/DOCX parsing is covered in the notebooks; the capstone corpus is PDF only).

## Week 9 — Hybrid search, reranking, query rewriting

Built and measured the course's advanced retrieval stack, **BM25 + dense fused with RRF → cross-encoder rerank**,
plus HyDE. On this golden set it does not beat W8's dense retrieval (precision@3 15/18 both; MRR 0.778 → 0.680), so
**the default stays dense**; every mode is one setting away.

```bash
pip install -r requirements.txt                    # adds rank-bm25
pip install -r requirements-local.txt              # cross-encoder for the rerank modes (PyTorch)
python scripts/measure_retrieval.py --delta docs/wk9-precision-delta.md     # 5 modes, retrieval metrics, ~$0
PIPELINE_RETRIEVAL=hybrid_rerank uvicorn api.main:app --port 8000          # logs "BM25 ready" + "cross-encoder ready"
uvicorn api.main:app --port 8000                                            # default: mode=dense
pytest                                                                      # 158 tests, offline
```

- [x] Track A notebooks (Day 1 hybrid search, Day 2 rerank + rewrite) run end to end: in the course folder
- [x] `src/rag/retrieval.py`: BM25, RRF, cross-encoder; `PIPELINE_RETRIEVAL` = dense | bm25 | hybrid | dense_rerank | hybrid_rerank
- [x] `scripts/measure_retrieval.py`: hit@3/@5 (the guide's precision@k), MRR@10, true precision, per-stage latency
- [x] Core: `docs/kpi/wk9-snapshot.md`, `docs/wk9-precision-delta.md`, ADR 0001 §15, ADR 0003 change log
- [x] Stretch: HyDE (`src/rag/query_rewrite.py`), measured twice and dropped (`docs/wk9-query-rewrite-trial.md`)
- [x] Activity: failure analysis of 5 questions (`docs/wk9-failure-analysis.md`)

The course's `qdrant_rag.py` doesn't exist here: retrieval is selected in `naive_rag.retrieve()`, which the API,
the UI stream and the eval all call. Precision is page-based because the golden set records pages, not chunk ids.

