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
  - `src/eval/` — Week 5–6 evaluation (golden set, judge, pairwise, RAG measures); Week 11 RAGAS metrics, 8-KPI dashboard, `eval_results` store
  - `src/rag/cache.py` — Week 10 semantic cache (SQLite, cosine threshold + identifier guard)
  - `src/rag/trace.py`, `src/debug/` — Week 12 per-stage pipeline trace, offline debugging drill, live trace
  - `src/rag/chunker.py`, `embeddings.py`, `store.py`, `retriever.py` — Milestone 2 file names: each re-exports the code above (`M2_SUBMISSION.md`)
  - `src/agents/` — Week 13 agent: four tools (`tools/`: search_documents, query_sql, calculate, search_web), the router (`router.py`: gpt-4o-mini function calling, or an offline stub), the loop (`agent.py`); Week 14 `defenses.py` (retry, circuit breaker, permissioning: `DefensePolicy`) and the cited-id guard on the agent's answer; Week 15 `memory.py` (allowlisted preference memory: answer format only; own DB, TTL, forget)
- `eval/` — Week 11 eval-as-code pytest suite and the baseline-anchored thresholds (`thresholds.json`)
- `docs/runbooks/`, `docs/debugging/` — Week 10 document-update and stale-cache runbooks; Week 12 failure taxonomy and debugging runbook
- `docs/eval/` — Week 11 eval guide, one report per eval run (`runs/`) and its console output (`console/`)
- `docs/dr/` — Design Review one-pagers (DR #1, DR #2) and the M2 one-pager (400–500 words, `dr2-onepager.md`)
- `M2_SUBMISSION.md` — Capstone Milestone 2: where each deliverable is, deviations from the brief, human review
- `data/questions.csv` — the 20 Week 2 lab questions (the course's lab-package set)
- `data/capstone_questions.csv` — the 20 capstone questions, each with its proposed source document (and page where confirmed)
- `data/document_metadata.csv` — Week 13: one row per corpus document (publisher, year, version, pages, chunk count) → the SQL tool's side-DB (`python -m scripts.seed_db`); `data/tool_selection_set.jsonl` — the 20 labelled questions for KPI 5
- `data/corpus/SOURCES.md` — the 15-document IMDA / PDPC / MAS corpus with official URLs (PDFs kept locally in the gitignored `data/corpus/raw/`)
- `logs/pipeline.log` — JSON log, one record per event
- `results.json` / `results.db` — latest run artefact / every run in SQLite
- `docs/adr/` — Architecture Decision Records (one per major design choice)
- `docs/runs/` — saved LLM outputs for evidence and reference
- `docs/kpi/` — weekly KPI snapshots (from Week 6)
- `docs/failure_oriented_design.md`, `docs/traces/wk14/` — Week 14 failure taxonomy → defenses per tool; the six gauntlet traces (JSON, synthetic data)
- `data/index/` — the RAG index (gitignored build artefact: `python scripts/build_index.py`)
- `data/memory_golden_set.jsonl` — Week 15 course drill set (9 questions); `data/memory_golden_set_capstone.jsonl` — our 12-question memory ON-vs-OFF set; `data/user_memory.db` — remembered preferences (gitignored, created on first use)
- `docs/when_not_to_use_memory.md` — Week 15: the four anti-patterns applied to the capstone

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

## Week 10 — Semantic cache + KB lifecycle

Two additions around the unchanged retrieval: a **semantic cache** in front of both endpoints, and a **safe update
flow** for documents. Repeated questions got 90 % faster and 99.8 % cheaper with byte-identical answers; documents
can be replaced, removed and rolled back without losing history.

```bash
python scripts/measure_wk10_cache.py                 # cold / warm / paraphrase passes + near-miss probe, ~$0.01
python -m scripts.cache_admin stats                  # cache entries and hits; `clear` empties it
python -m scripts.update_document "data/corpus/raw/MAS Notice FSM-N05.pdf" --dry-run     # what an update would do, $0
python -m scripts.update_document "data/corpus/raw/MAS Notice FSM-N05.pdf"               # replace a document (clears the cache)
python -m scripts.update_document "MAS Notice FSM-N05.pdf" --history                    # versions; roll back with --restore <time>
# .env: PIPELINE_CACHE=on|off · PIPELINE_CACHE_THRESHOLD=0.95 · PIPELINE_CACHE_GUARD · PIPELINE_CACHE_DB=data/cache.db
```

- [x] Track A notebooks (Day 1 caching, Day 2 KB lifecycle) run end to end: in the course folder
- [x] `src/rag/cache.py`: cosine 0.95 **+ identifier guard**: look-alike questions (3A vs 3C, FSM-N05 vs N06) gave 3/8 false hits at 0.95 alone, 0/8 with the guard
- [x] Warm pass −90 % p50 (2.53 → 0.24 s), −99.8 % cost; paraphrases 3/20 hits; evals bypass the cache
- [x] Tombstones: old chunks get `deleted_at` (filtered with IsEmptyCondition; IsNull matched 0 of 5,230), history kept, `--restore` rolls back; hit@3 15/18 throughout
- [x] `docs/runbooks/document_update.md`, stale-cache incident runbook + drill (`docs/runbooks/wk10_incident_*`), `docs/kb-changelog.md`
- [x] `docs/kpi/wk10-snapshot.md`, ADR 0001 §16; Stretch: cold-start priming (`docs/wk10-cold-start-primed.md`)

## Week 11 — Evaluation as code: RAGAS + the 8-KPI dashboard

The golden set now runs through **RAGAS** (faithfulness, answer relevance, context precision, context recall) plus
the W5 judge for task success, and every row is stored in `data/answers.db` (`eval_results`, tagged with
`kb_version`). Two live baseline runs set the regression bars; a pytest suite enforces them. Baseline: task success
8/20, faithfulness 0.72–0.74 (18 answerable): retrieval is the constraint. Full guide: `docs/eval/README.md`.

```bash
python3.12 -m venv ../.venvs/ragas-eval && ../.venvs/ragas-eval/bin/pip install -r requirements-eval.txt   # RAGAS stays out of the app venv
.venv/bin/python scripts/run_ragas_eval.py rows   --label <label>      # the 20 golden questions through the app, ~$0.004
../.venvs/ragas-eval/bin/python scripts/run_ragas_eval.py score --label <label>   # RAGAS, gpt-4o judge, ~$0.5
.venv/bin/python scripts/run_ragas_eval.py report --label <label>      # task success, 8 KPIs, answers.db, docs/eval/runs/<label>.md
EVAL_RUN=<label> .venv/bin/python -m pytest eval -q                     # the regression gate
python -m pytest eval -q                                                # offline suite (synthetic rows), $0
```

- [x] Track A notebooks 1–2 (the four RAG metrics + task-success judge; eval as code + the 8-KPI dashboard) run end to end: in the course folder
- [x] `src/eval/ragas_metrics.py`, `harness.py`, `kpi.py`, `results_store.py`; `scripts/run_ragas_eval.py` (rows / score / report / compare)
- [x] Two live baselines (`wk11-live-1/2`) + a cache pass; thresholds = lowest run − max(spread, 0.03) on 18 answerable (`eval/thresholds.json`)
- [x] `eval/` suite: offline proxies on every commit, live gate with `EVAL_RUN`
- [x] `docs/kpi/wk11-snapshot.md` (8 KPIs; tool success and escalation N/A until W13 / W17), ADR 0001 §17
- [x] Activity: diagnosing a broken eval report (`docs/wk11-activity-bhanu.md`)

## Week 12 (12.1) — RAG debugging + M2 / Design Review #2

A debugging toolchain on the real pipeline: a **per-stage trace** of every query, an offline drill of six seeded
failures, a 4-bucket failure taxonomy (retrieval · generation · prompt · infra) and a 5-step runbook. Used on the
capstone it isolated g011 to retrieval (the answer list sits one chunk after its lead-in, at rank 4). k = 5 was
measured against a rule set beforehand and **not adopted**; k stays 3. Phase 2 closed at M2 (ADR 0001 v2).

```bash
python scripts/debug_drill.py list                   # the six symptoms; `run S1` shows the trace, `grade S1 retrieval` checks you
python scripts/trace_query.py --golden g011          # live trace of one golden question, relevant chunks marked
python scripts/trace_query.py --golden g011 --k 10   # the same, deeper retrieval
python scripts/m2_check.py --run-eval --api http://localhost:8000      # M2 readiness (start the API first)
```

- [x] Track A notebooks 1–2 (Day 1 debugging; Day 2 the M2 milestone + DR #2) run end to end: in the course folder
- [x] `src/rag/trace.py`, `src/debug/` (drill pipeline, scenarios, live trace), `scripts/debug_drill.py`, `scripts/trace_query.py`
- [x] Drill 6/6 classified from the traces (`docs/wk12-drill-diagnosis.md`); own system: `docs/wk12-debug-trace.md`
- [x] `docs/debugging/rag_failure_taxonomy.md`, `docs/runbooks/rag_debugging.md`
- [x] k = 5 (2 live runs): task success +7.5 pp against a pre-set +10 pp, fixed g011 and g006, broke g001 → not adopted
- [x] M2: KPI #4 reconciled to page hit@3 (0.83), `docs/kpi/wk12-snapshot.md`, ADR 0001 §18 (v2), `docs/dr/dr2-summary.md`
- [x] `scripts/m2_check.py`: the course checker, with its one-pager file-name bug fixed

## After DR #2 — acting on the review

DR #2 scored 18/20 ("quality and safety claims need tighter qualification"). The challenges, responses and every
change since are in **ADR 0001 §19**; the one-pager was revised to match.

```bash
python scripts/compare_runs.py --a wk11-live-1,wk11-live-2 --b wk12-k5-1,wk12-k5-2 --name-a "k = 3" --name-b "k = 5"   # paired, per question, $0
.venv/bin/python scripts/run_ragas_eval.py label-declines --labels <label> …     # decline labels for older runs (~$0.001)
# .env: PIPELINE_SYSTEM_PROMPT_FILE=data/prompt-v2.txt (default) | prompt-v3.txt | prompt-v3.1.txt   (clear the cache after switching)
pytest                                               # 214 tests at the time, offline (+ `pytest eval`: 27)
```

- [x] `scripts/compare_runs.py`: per-question outcomes, run-to-run flips and a sign test (k = 5's real effect: g006 + g011 vs g001)
- [x] Document updates fixed: insert → tombstone the old ids → clear the cache even on failure, so a document always has a live version. Fault-injection tests in `tests/test_tombstones.py`; **tested offline only** (in-memory Qdrant)
- [x] Refusal redirects: v2 sent out-of-scope questions to unrelated documents. Prompt v3 removed the redirect but gave no pointer; v3.1 gives a correct pointer (hand-checked 4/4) but declines 5 answerable questions. Both measured against rules written in advance, both **not adopted**: v2 stays the default
- [x] Eval gate: faithfulness and relevance over answered rows only; declines labelled per row and gated separately (`_refusals` in `eval/thresholds.json`); hand corrections in `eval/decline_overrides.json`
- [x] KPI 1 target revised 3.5 → 3.0 before the holdout run: the oracle condition scored 3.25
- [ ] Phase 3: chunk-level answer labels, one retrieval fix (lists with their lead-in), an unseen holdout set, lifecycle tests on the cloud cluster

## Milestone 2 (M2) submission

The Capstone Milestone 2 brief names files the weekly labs built under other names. `M2_SUBMISSION.md` maps each
of its 10 deliverables to the code, lists where the build differs from the brief (Qdrant, not Chroma; the M1 golden
set's 14 / 4 / 2 mix; dense retrieval shipped) and why, and where the human review is.

```bash
python -m scripts.kb_add    "data/corpus/raw/<new>.pdf"            # add a NEW document (refuses one already live)
python -m scripts.kb_update "data/corpus/raw/MAS Notice FSM-N05.pdf"  # replace a live document (--history / --restore)
python -m scripts.kb_delete "MAS Notice FSM-N05.pdf"                # soft delete (tombstones; reversible)
pytest                                                             # 226 tests, offline (+ `pytest eval`: 27)
```

- [x] `src/rag/chunker.py`, `embeddings.py`, `store.py`, `retriever.py` and `ask_rag()`: the brief's names over the shipped code (re-exports, not copies; `tests/test_m2_layout.py`)
- [x] `scripts/kb_add.py`, `kb_update.py`, `kb_delete.py` over `scripts/update_document.py` (`--only add|update` guard)
- [x] ADR 0003 accepted at M2: §8 shipped architecture, retrieval approach (hybrid/rerank, heading chunks, k = 5 measured and rejected), trade-offs
- [x] DR #2 one-pager, 486 words (`docs/dr/dr2-onepager.md`; the PDF is in the submission zip only)

## Week 13 — Tool calling, API agents & structured data (Phase 3 opener)

The assistant becomes an agent: it decides which tool fits, calls it, reads the result and answers. Four tools, each
built to the four design principles (name · typed schema · model-facing description · declared idempotency):
**search_documents** (our retrieval, as a tool), **query_sql** (read-only SQL over the corpus's metadata),
**calculate** (no `eval`) and **search_web** (offline placeholders unless `TAVILY_API_KEY` is set). Decisions: ADR 0004.
The course notebooks (`AI-RAG_W13_Notebook_1`: tool interface, agent loop, tool-design clinic; `_2`: the three tools,
SQL safety rails, tool-selection accuracy) both run clean offline.

```bash
python -m scripts.seed_db                                   # side-DB for query_sql (15 docs, 874 pages, 5,230 chunks)
python -m scripts.tool_clinic list                          # the W13 activity: six broken tools
python -m scripts.tool_clinic grade C1 <principle>          # check a diagnosis
python -m scripts.tool_clinic lint good                     # the four capstone tools: all four principles pass
python -m scripts.selection_eval                            # KPI 5 offline (stub router: mechanics only, $0)
python -m scripts.selection_eval --llm --label w13-llm-1    # KPI 5 live, gpt-4o-mini (~$0.008)
uvicorn api.main:app --port 8000                            # POST /agent returns every step
streamlit run ui/app.py --server.port 8501                  # pick "Agent (W13)"
pytest                                                      # 271 tests, offline (+ `pytest eval`: 27)
```

- [x] `src/agents/`: the course's Tool contract, loop and routers, ported; our own `search_documents` tool (publisher / year filters, chunk ids)
- [x] `query_sql` over the real corpus metadata, with three rails that stop a write (keyword check → authorizer → read-only connection) and an audit log the agent can't read (`docs/runbooks/sql_as_a_tool_safety.md`)
- [x] **KPI 5 live**: tool-selection accuracy 20/20 in two gpt-4o-mini runs (n = 20, at the ceiling), $0.00041 per question; answer checks reported separately (sql_5 wrong: a `LIKE` pattern missed the title) (`docs/kpi/wk13-snapshot.md`)
- [x] Five course bugs fixed, each with a failing test first: "15% of 890" → 15; a leading "(" dropped; Finance → 'FINANCE' (0 rows); the SQL guard refusing `LIKE '%Create%'` and `replace()`; the linter failing `Optional` parameters (ADR 0004 §4)
- [x] `POST /agent` + Streamlit "Agent (W13)" mode (`/ask` unchanged); ADR 0004; ADR 0001 §20; `docs/tool_design_principles.md`
- [x] Tool-design clinic: my diagnoses graded 5/6 (`docs/wk13-tool-clinic.md`)
- [x] Evidence: `docs/kpi/wk13-screenshots/` (terminal runs, the UI in both modes, `/agent` checks)
- [x] Clinic write-up: the Why / Fix columns and the Part 3 note (`docs/wk13-tool-clinic.md`)
- [x] W14 carry-overs: cited-id guard on `/agent` and the query_sql title-matching fix done (ADR 0005); refusal gate and a harder selection set still open

## Week 14 — The raw agent loop & failure-oriented design

The agent now survives tool failures instead of passing them on. The W13 loop stays the only loop; every tool call
goes through a `DefensePolicy` (`src/agents/defenses.py`), with one defense per failure category:
- **transient**: retry with backoff, idempotent tools only;
- **permanent**: fast-fail;
- **silent**: the cited-id guard;
- **cascading**: a circuit breaker on search_documents and search_web;
- **adversarial**: permissioning for any side-effecting tool, plus query_sql's read-only rails;
- plus the 4-step budget.

`/agent` steps now report `status` (ok · degraded · blocked); the answer reports `stop_reason` and
`dropped_citations` (additive, contract v1). The Streamlit Agent mode shows ✓ / ⚠ / ⛔. Decisions: ADR 0005.
The course notebooks (`AI-RAG_W14_Notebook_1`: the raw ReAct loop; `_2`: defenses, gauntlet, tests) both run clean offline.

```bash
python3 scripts/failure_gauntlet.py list                    # the W14 activity: six injected failures
python3 scripts/failure_gauntlet.py run S1                  # one trace + survived (no category shown)
python3 scripts/failure_gauntlet.py grade S1 <category>     # check a diagnosis
python3 scripts/failure_gauntlet.py run-all --save docs/traces/wk14   # failure_survival_rate (S1–S5) + runaway guard
python -m scripts.live_failure_check --label w14-live-2     # the same five categories, gpt-4o-mini + Qdrant (~$0.002)
python -m scripts.selection_eval --llm --label w14-llm-1    # KPI 5 re-check (~$0.008)
pytest                                                      # 295 tests, offline (LLM mocked)
```

- [x] `src/agents/defenses.py` on the W13 loop; search_documents and query_sql raise typed errors (search_documents used to swallow every Qdrant/OpenAI error as an ordinary result)
- [x] Course bugs fixed, each with a failing test first: permanent errors tripped the breaker (P1); retries counted per attempt (P2); retries ignored `idempotent` (P4); HALF_OPEN let every caller through (P5); a one-name write gate (ADR 0005 §3)
- [x] Failure gauntlet on our four tools: **failure_survival_rate 5/5**, runaway guard fires; negative control fails without the policy; traces in `docs/traces/wk14/`
- [x] Live check: `w14-live-1` 4/5 found that ids cited as a list slipped past the cited-id guard → fixed test-first → `w14-live-2` **5/5** (same rules, written first)
- [x] KPI 5 re-check `w14-llm-1`: 20/20; sql_5 now answers version 1.1 (W13: "no record") (`docs/kpi/wk14-snapshot.md`)
- [x] `/agent` status fields + `/metrics` breaker state; Streamlit ✓ / ⚠ / ⛔ per step; ADR 0005; ADR 0001 §21; `docs/failure_oriented_design.md`
- [x] Evidence: `docs/kpi/wk14-screenshots/` (01–12 terminal runs, 13–17 UI: ok, the model's own refusal, degraded, circuit open, blocked)
- [x] Failure gauntlet: my blind diagnoses graded 6/6 (`docs/wk14-failure-gauntlet.md`, Part 1)
- [x] Review the Part 2 (circuit breaker + permissioning) and Part 3 (search_documents profile) write-up in `docs/wk14-failure-gauntlet.md`
- [ ] W15 carry-overs: say so when a degraded search leaves the answer ungrounded; doc_1's repeated searches; the harder selection set

## Week 15 — Agent memory: prove it helps before you adopt it

The agent can now remember one **stable preference** per user: answer format (bullets · prose). Nothing else is
stored. The course's state-based layer was ported and narrowed
(`src/agents/memory.py`):
- an allowlist with fixed values;
- our own template text in the prompt, never the user's words;
- its own gitignored DB (`data/user_memory.db`);
- a 90-day TTL;
- `remember …` / `forget …` handled without a model call.

It runs only when `/agent` gets a `user_id`. Without one, the agent is the W14 agent. Decisions: ADR 0006.

It was **measured live before being exposed**: gpt-4o-mini + Qdrant, memory ON vs OFF, 12 questions, two runs, with
the rule written first. The format preference was honoured 3/4 and 4/4 ON vs 1/4 OFF (gain +2, +3), with no
stateless regression and no harm on conflict questions → **KEEP (limited)**. A second preference, publisher
focus, showed no effect (0/2) and was dropped (ADR 0006 §8.1). So `/agent` gained an optional `user_id` (+ `memory_used`, `memory_note`), with
`GET`/`DELETE /memory/{user_id}` (additive, contract v1), and the Streamlit Agent mode a **"My preferences"** panel.
The panel is **demo only: no login**, so anyone who types an id sees its preferences.

```bash
python3 scripts/memory_eval.py list                          # the W15 activity: nine questions (no labels shown)
python3 scripts/memory_eval.py run Q1                        # memory ON vs OFF for one question
python3 scripts/memory_eval.py grade Q1 <helps|hurts|neutral>
python3 scripts/memory_eval.py compare                       # per-question effects + the course verdict (after grading)
python -m scripts.memory_measure --label w15-mem-1           # live ON vs OFF, gpt-4o-mini + Qdrant (~$0.011)
python -m scripts.memory_measure --label x --verdict w15-mem-1 w15-mem-2   # apply the rule to saved runs, no model calls
pytest                                                       # 323 tests, offline (LLM mocked)
```

In the UI (API on :8000, Streamlit on :8501): choose **Agent (W13)** → open **My preferences** → type a user id → pick
an answer format → **Save preferences** → ask a question (the steps line shows "🧠 used your preferences") →
**Forget everything**.

- [x] `src/agents/memory.py`; agent hooks (load → inject → update) in `agent.py`; `context` passed to the router only when memory is used
- [x] Course bugs fixed with failing tests first: B1 the eval wiped real users' memory (shared side-DB + `seed()`); B2 a capitalised key couldn't be forgotten; B3 persisted prompt injection through the system prompt. Documented: B4 the drill's effect comes from the label, B5 TTL measures write age, not truth (ADR 0006 §3)
- [x] Drill ported to `scripts/memory_eval.py`: temp DBs only, answer key behind `answers`, plus a capstone-allowlist column
- [x] Live measurement `w15-mem-1` / `-2` (`docs/eval/runs/`), verdict KEEP; a hand-check found one false pass (a step-budget stop passed the prose check) → check fixed, rows re-graded, verdict unchanged
- [x] `/agent` `user_id` + `/memory`; UI "My preferences" panel (demo only); ADR 0006; ADR 0001 §22; `docs/when_not_to_use_memory.md`; `docs/kpi/wk15-snapshot.md`
- [x] Evidence: `docs/kpi/wk15-screenshots/`
- [x] Memory-honesty drill: my blind classification of Q1–Q9 graded **9/9** (`docs/wk15-memory-drill.md`, Part 1)
- [x] Review the Part 2 (verdict reading) and Part 3 (capstone decision) write-up in `docs/wk15-memory-drill.md`
- [x] publisher_focus dropped from the allowlist (no measured effect)
- [ ] W16 carry-overs: auth before real users; measure the real repeat rate; doc_1's repeated searches
