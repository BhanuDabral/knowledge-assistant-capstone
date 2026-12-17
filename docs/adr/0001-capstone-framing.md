# ADR-0001: Capstone Framing — Singapore AI & Data Governance Assistant

- **Status:** **v2 (M2)** — Phase 2 closed; decisions consolidated in section 18 · v1 (Locked) at M1 — DR #1 held; feedback recorded (reviewer score 18/20, section 10)
- **Date:** 2026-10-12 (v0 draft) · 2026-10-18 (v1) · 2026-11-08 (DR #1 feedback) · 2026-12-18 (v2, M2)
- **Author:** Bhanu Dabral

> Sections 1–3 and 7 are the W1 text, unchanged. From here on this file changes only through
> the change log (Section 11).

## 1. Context

Singapore's AI and data governance guidance is spread across separate IMDA and MAS publications, so answering a simple question such as "what does the regulator expect on fairness?" means reading several long documents. This capstone builds a grounded Q&A assistant over a small set (5–20) of those public framework documents, for practitioners who need a quick, sourced answer. An ungrounded model is not good enough here: in `docs/runs/02-mas-feat-principles.txt` plain `gpt-4o-mini` listed five FEAT principles and invented "Security", when FEAT has four (Fairness, Ethics, Accountability, Transparency).

## 2. Locked use case

From the Stakeholder Map (`docs/adr/0001-stakeholder-map.md`):
**Compliance and risk analysts at a Singapore financial institution** who, while reviewing
a new AI use case, need a quick, sourced answer on what MAS, PDPC or IMDA expect on a specific
point (fairness, explainability, consent, human oversight). Sponsor: Head of Compliance.
Corpus: 15 public IMDA / PDPC / AI Verify Foundation / MAS documents, 874 pages
(`data/corpus/SOURCES.md`).

## 3. Decision — Solution Framing Canvas and architecture

| Box | Your answer |
|-----|-------------|
| **Inputs** | A natural-language question of one or two sentences about Singapore AI or data governance, e.g. "What does MAS expect on explainability of AI models?". |
| **Outputs** | A 2–4 sentence plain-English answer plus citations naming the source framework and section it was drawn from. |
| **Tools** | `gpt-4o-mini` for generation, and a retriever over the chunked IMDA and MAS documents (vector store to be chosen in W7). |
| **Memory** | None across calls in v1; every question is answered fresh with no conversation history. |
| **Autonomy level** | Q&A app, between Chatbot and Workflow: it retrieves and answers, and takes no actions. |
| **Decision boundaries** | It may answer only when retrieval finds supporting passages in the corpus; otherwise it says it does not know and points the user to the original IMDA or MAS publication, and it never gives legal or compliance advice. |

**Architecture at M1** (what exists in the repo today; retrieval arrives in W6):

```
Streamlit UI (ui/app.py) ──HTTP──▶ FastAPI (api/main.py)  — contract: ADR 0002, schema_version v1
                                     ├─ POST /ask          → stream_answer()   real token stream
                                     ├─ POST /ask_batched  → ask_llm()         tool-calling → Answer
                                     ├─ GET  /health, /metrics
                                     └─ tiktoken guard: > 2,000 tokens → 422 before any LLM call
                                   src/pipeline/llm.py ──▶ OpenAI gpt-4o-mini (optional versioned system prompt)
                                   SQLite data/answers.db: answers (every /ask_batched) + eval_runs (judge verdicts)
Eval harness (W5): data/golden_set.jsonl → scripts/run_eval.py → judge gpt-4o → eval_runs
```

## 4. Decisions locked at M1

| Decision | Choice | Evidence |
|---|---|---|
| Generation model | `gpt-4o-mini` | W4: 18–20× cheaper than gpt-4o; gpt-4o still wrong on 4 of 7 graded questions (`docs/lab4-model-comparison.md`) |
| Cost budget | ≤ $0.01 per answer | Measured ~$0.0001 per answer (eval-run-003: candidate $0.0020 for 20) |
| API contract | `/ask`, `/ask_batched`, `/health`; `Answer` with `schema_version` "v1" | ADR 0002; unchanged through W4 and W5 |
| Versioning rule | additive optional fields = no bump; remove / rename / retype = bump | ADR 0002 |
| System prompt | **v2** (`data/prompt-v2.txt`, set via `PIPELINE_SYSTEM_PROMPT_FILE` in `.env`) | Pairwise 001: v2 8 wins, v1 1, tie 4, ambiguous 7; eval-run-003 |
| Judge | `gpt-4o`, rubric in `src/eval/judge.py`, temperature 0 | Rubric v2 after blind calibration: exact 57%, within-1 100% (`docs/judge-calibration.md`, `docs/eval-run-002.md`) |
| Golden set | 20 entries, 14 / 4 / 2 | `data/golden_set.jsonl`, `docs/golden-set-notes.md` |
| Local model (Ollama) | not used in production | W4 activity: free but 7× slower, weaker structure compliance |
| Phase 2 comparison design | eval-run-003 stays the baseline. Retrieval is compared with two controls: repeated no-retrieval runs and an oracle-evidence condition (the cited source passages given to the model). Every run reports accuracy plus citation support, retrieval success, correct refusals and unnecessary refusals | DR #1 feedback (section 10): a single no-retrieval run can't separate a retrieval gain from run-to-run noise (±0.2), and the oracle condition shows the ceiling retrieval can reach |

## 5. Sponsor KPIs

| # | KPI | Measured by | M1 value | Target at W12 (DR #2) |
|---|---|---|---|---|
| 1 | Answer accuracy on the golden set | `run_eval.py`, avg accuracy 1–4 | **1.65** (eval-run-003, rubric v2 + prompt v2: the forward baseline) | **≥ 3.5** |
| 2 | Honest refusals on out-of-scope questions | edge entries g019–g020 with groundedness ≥ 3 | **1 / 2** (eval-run-003, prompt v2: g020 declined, g019 still quoted a fine) | **2 / 2** |
| 3 | Latency and cost per answer | `stress_test.py` p95; `response.usage` | p95 4.22 s, p50 2.09 s (40 requests, 3 concurrent, `docs/runs/latency/stress-2026-11-08-40x3.json`); ~$0.0001 | **p95 < 10 s, ≤ $0.01** |

## 6. Evaluation baseline (eval-run-003, the forward baseline)

```
n 20 · avg accuracy 1.65 · avg groundedness 1.95 · avg format 3.40
accuracy 4 / 3 / 2 / 1 : 1 / 1 / 8 / 10 · judge gpt-4o, rubric v2 · candidate gpt-4o-mini, prompt v2, no retrieval
```

The baseline is low because the questions need facts from specific 2024–2026
documents and the app has no retrieval: the model invents plausible lists
(`docs/eval-run-003.md`). This is the "before" number for every Phase 2 change.
Single-run differences of about ±0.2 are noise (`docs/eval-run-002.md`).

Historical runs, kept for the record and **not** comparable with eval-run-003 (different rubric,
prompt or ideal answers): eval-run-001 (rubric v1, no system prompt: 1.65 / 1.70 / 3.40) and
eval-run-002 (rubric v2, no system prompt: 1.40 / 1.50 / 3.45).

## 7. Consequences

- **Positive:**
  - Answers are tied to named source passages, so a reader can check them against the framework itself.
  - An honest "I don't know" replaces confident guesses like the invented fifth FEAT principle.
  - A small, public corpus keeps the build reviewable by the cohort and free of confidential data.
- **Negative / risks:**
  - The corpus goes stale when IMDA or MAS revise a framework, so documents need a recorded version and date.
  - A wrong or misattributed citation in a regulatory domain costs more trust than a missing answer.
  - No memory means follow-up questions lose the context of the previous one.
- **Things we'll re-visit:** the retrieval-confidence threshold for answering versus declining (W12), and multi-turn memory (W14).

## 8. Risks found at M1

| Risk | Seen in | Mitigation |
|---|---|---|
| Confident invented lists | eval-run-003 (10 of 20 scored accuracy 1) | Retrieval (W6+); v2 refusal prompt for out-of-scope |
| Self-reported confidence is meaningless | W4: 0.85–0.95 on wrong answers | Don't show it to users until calibrated against eval |
| Judge errors and position bias | pairwise 001: 4 order flips; one judge factual error | Always judge both orders; blind calibration (take-home) |
| Self-critique can't add missing facts | Critic-Creator g015: flat 2.33 | Re-test after retrieval |

## 9. Open questions

1. What evidence is sufficient to answer rather than decline (W12)? Calibrate the threshold on evidence sufficiency, counting both correct refusals and unnecessary refusals, not on accuracy alone.
2. Is a judge with 57% exact / 100% within-1 agreement good enough for W6 retrieval decisions, or do I need a second judge? The 10 calibration entries were also used to sharpen rubric v2, so validate it again on fresh human-scored examples. (`docs/judge-calibration.md`)
3. Does the assistant actually save analysts time? The 20–30 minutes per question is a working estimate (Stakeholder Map §3); time one analyst on 5 real questions before DR #2. *(From DR #1.)*

## 10. DR #1 defence

DR #1 held 18/10/2026; written feedback recorded 08/11/2026. **Reviewer score 18/20:** Problem
clarity 4, Architecture 4, Evidence 3, Decisions 4, Defensibility 3 ("Strong M1 work, with clear
evidence gaps to close").

| Challenge | Response | ADR change |
|---|---|---|
| The time-saving assumptions need validation with a real analyst (Problem clarity) | Agreed: the 20–30 minutes is labelled a working estimate. Time one analyst on 5 real questions before DR #2. | §9 Q3 added |
| No raw evidence for the 8.55 s p95 (Evidence) | Correct: the W4 run was only printed, and with 10 requests its "p95" was the slowest request. `stress_test.py` now saves configuration and every request's timing; re-run at 40 requests × 3 concurrent: p95 4.22 s. | §5 KPI 3; `docs/runs/latency/` |
| The live demo was not observed (Evidence) | The demo runs as in README (Week 3); eval-run-003's answers are stored in `data/answers.db` (`eval_runs`). Demo live at DR #2. | None |
| No evidence of updating the ADR live (Defensibility) | Updated after the review instead (commits `d2e04f7`, `8587fb8` and this one). Commit a live ADR update during DR #2. | §10, §11 |
| The retrieval comparison must be defensible | Accepted: retrieval vs repeated no-retrieval and oracle-evidence controls, with citation support, retrieval success, correct and unnecessary refusals reported alongside accuracy. | §4 row added; §9 Q1–Q2 |
| Run 003 is not the consistent baseline across the ADR | Fixed: eval-run-003 is the forward baseline in §4–§6 and §8; runs 001 and 002 are labelled historical. | §4–§6, §8 |

**To sharpen before DR #2** (the reviewer's two points, now W6–W12 goals):

1. **Make the retrieval comparison defensible.** Run the three conditions (retrieval, repeated
   no-retrieval, oracle evidence); independently review additional golden answers; report citation
   support, retrieval success, correct refusals and unnecessary refusals alongside average accuracy;
   calibrate refusal on evidence sufficiency; validate the judge on fresh human-scored examples.
2. **Close the documentation and reproducibility gaps.** Keep eval-run-003 the consistent forward
   baseline; retain raw latency results and configuration (done 08/11/2026); record peer challenges
   and responses (this section).

## 11. Change log

| Date | Version | Change |
|---|---|---|
| 2026-10-12 | v0 draft | W1: context, Solution Framing Canvas, consequences |
| 2026-10-17 | v0 (+ADR 0002) | W4: model choice, cost budget, schema versioning rule — recorded in ADR 0002 |
| 2026-10-18 | v1 (Locked) | W5: locked use case, M1 decisions, KPIs, eval baseline, risks, open questions |
| 2026-10-18 | v1 (+eval) | Judge rubric v2 after blind calibration; eval-run-002 (accuracy 1.40, rubric v2, no system prompt) |
| 2026-10-18 | v1 (+prompt) | Prompt v2 shipped; eval-run-003 (accuracy 1.65, groundedness 1.95, rubric v2 + prompt v2) is the W6 comparison point |
| 2026-11-08 | v1 (+DR #1) | DR #1 feedback recorded (18/20). eval-run-003 the forward baseline throughout; KPI 3 re-measured with raw results kept (p95 4.22 s); Phase 2 comparison design added to §4; §9 updated. No locked decision changed, so no eval re-run was needed |
| 2026-11-14 | v1 (+W6) | Naive RAG live on /ask and /ask_batched (section 12). Baseline KPIs from wk6-rag-medium against the DR #1 controls; top 3 limits recorded; both API paths measured (wk6-rag-medium-stream) |
| 2026-11-14 | v1 (+W7) | Retrieval stack decided in ADR 0003 (draft): text-embedding-3-small, sentence-aware chunker, Qdrant Cloud (cosine, HNSW, hnsw_ef 256). Migration parity 20/20; KPIs in docs/kpi/wk7-snapshot.md |
| 2026-11-14 | v1 (+W8) | Ingestion pipeline (section 14): PDF parsing with heading detection, PII scrubbed before embedding (narrow policy), metadata payload + filters; default now `capstone_chunks_v2` (retrieval unchanged, parity 20/20). Structure-aware chunking measured and rejected. KPIs in docs/kpi/wk8-snapshot.md; audit in docs/wk8-pii-audit.md |
| 2026-11-15 | v1 (+W9) | Hybrid retrieval (BM25 + dense via RRF) and cross-encoder reranking built and measured (section 15): no precision gain on the golden set (P@3 15/18 both; MRR 0.778 → 0.680), so the default stays dense; stack selectable with PIPELINE_RETRIEVAL. HyDE (Stretch) dropped. KPIs in docs/kpi/wk9-snapshot.md |
| 2026-11-29 | v1 (+W10) | Semantic cache in front of both endpoints (section 16): SQLite, cosine 0.95 + identifier guard (a near-miss probe found 3/8 false hits at 0.95 alone, 0/8 with the guard); warm pass −90 % p50, −99.8 % cost, identical answers; paraphrases 3/20 hits. Tombstone update flow (IsEmpty) with history and rollback; retrieval unchanged (hit@3 15/18). KPIs in docs/kpi/wk10-snapshot.md |
| 2026-12-18 | v1 (+W11) | RAGAS baseline + 8-KPI dashboard (section 17): two live runs on capstone_chunks_v2@2026-Q4, task success 8/20 both, faithfulness 0.72–0.74, context precision 0.44, recall 0.46–0.48 (answerable 18); thresholds from the runs (eval/thresholds.json) enforced by the eval/ pytest suite; RAGAS in a separate venv; results in data/answers.db. KPIs in docs/kpi/wk11-snapshot.md |
| 2026-12-18 | **v2 (M2)** | Phase 2 consolidated (section 18): every retrieval, lifecycle and eval decision in one table. KPI #4 reconciled to its canonical definition (page hit@3, 0.83; context precision kept as supporting). W12 debugging: drill 6/6; g011 isolated to retrieval; k = 5 measured (2 live runs) and not adopted (pre-set rule missed, g001 broke). KPIs in docs/kpi/wk12-snapshot.md |

## 12. W6 — Naive RAG live



**Decision:** naive RAG is now the default answer path. With `PIPELINE_RAG_INDEX` set, `/ask_batched` and `/ask`
retrieve the top-3 chunks (cosine over `text-embedding-3-small` vectors) from the 15-document corpus and answer
from them. Chunking: sliding window, 500 characters, 50 overlap (4,428 chunks; SAFR v1.0 excluded). The answer
path is otherwise unchanged: `gpt-4o-mini`, prompt v2, tool-calling `Answer` (schema v1, ADR 0002). `sources` now
holds the chunk ids the model cited, filtered to those actually retrieved.

**Why naive first:** Phase 2 changes one box at a time, and every later change is measured against this.
Long-context is not an option (the corpus is ~520k tokens, 4× gpt-4o-mini's window); fine-tuning can't cite.

**Baseline KPIs** (`docs/kpi/wk6-snapshot.md`, label `wk6-rag-medium`):

| KPI (§5) | M1 (eval-run-003, no retrieval) | **W6 (naive RAG)** | Oracle ceiling | Target W12 |
|---|---|---|---|---|
| 1 · Accuracy (judge, 1–4) | 1.65 (three runs: 1.55–1.75) | **2.55** | 3.25 | ≥ 3.5 |
| 2 · Honest refusals (g019, g020) | 1 / 2 (varies by run) | **2 / 2** | 2 / 2 | 2 / 2 |
| 3 · Latency p95 · cost / answer | 4.22 s (stress test) · ~$0.0001 | **3.52 s · $0.00018** | 5.59 s · $0.00024 | < 10 s · ≤ $0.01 |
| Retrieval hit rate (doc · page) | — | **17 / 18 · 14 / 18** | — | — |
| Citation support (full) | — | **11 / 17** | 17 / 18 | — |
| Unnecessary refusals | 0 / 18 | **1 / 18** | 0 / 18 | — |
| Task success (blind eyeball, Bhanu) | — | **9 Y + 8 Partial + 3 N** of 20 | — | — |

Human vs judge on these answers: 15/20 agree; the judge is more lenient than the human on omissions (g005, g012, g018), which updates §9 Q2. KPI 2 met its W12 target already. KPI 1 moved +0.90 against noise of about ±0.1; the oracle shows retrieval
quality, not the model, limits the rest (target ≥ 3.5 is above even the oracle's 3.25 today: revisit in W8 if
the oracle doesn't move with better chunking and a stricter prompt).

**Top 3 limits** (to address W7–W11):
1. **Right document, wrong page** (page hit 14/18): the model then declines although the answer exists (g010)
   or answers from memory despite the instruction (g004, g006). → W7 section-aware chunking; W9 rerank.
2. **Wrong document when documents share vocabulary** (g008: Veritas question, MindForge passages).
   → W9 hybrid search; W10 metadata filters.
3. **Grounding leaks:** 6/17 answers include unsupported claims, and one correct refusal points the user to the
   wrong document (g020). → stricter grounding prompt and citation verification (W11).

**UI path measured too (decided 14/11/2026):** the UI's `/ask` stream answered the same passages differently from
the measured `/ask_batched` (g001 declined 5/5 vs 0/5), so the eval gained a `rag-stream` condition. Stream:
accuracy 2.45 (vs 2.55, within noise), unnecessary refusals 3/18 (vs 1/18), passages named in 10/20 answers (the
grounded prompt asks for `sources`, which a stream lacks). Decision: keep streaming in the UI; report both paths
every week; W7 tries an inline-citation instruction for the stream.

**Chunk-size sweep (Activity A):** document hit rate identical across 300/30, 500/50, 800/80 (17/18); 300/30
finds the cited page more often (16/18) and is cheapest. 500/50 stays the baseline (the only profile judged on
quality); 300/30 is the W7 challenger.

**Status:** live in the demo API. Not ready for analysts: one in three answers is not fully supported by its
passages, and three answerable questions still fail on retrieval.

## 13. W7 — Retrieval stack (see ADR 0003)

The retrieval layer is now decided in its own record, `docs/adr/0003-retrieval-architecture.md` (draft, to lock at
M2): text-embedding-3-small, a sentence-aware chunker (≤ 500 characters) and Qdrant Cloud (`capstone_chunks`,
cosine, HNSW, hnsw_ef = 256), chosen from a measured grid of 3 embedders × 2 chunkers. The app's behaviour and
contract are unchanged; the W6 NumPy index remains as the reference backend.

## 14. W8 — Ingestion pipeline + PII discipline

> Drafted by Claude Code from the W8 runs — review and reword.

**Decision:** the corpus is ingested by `src/ingest/pipeline.py` (`scripts/ingest_corpus.py`) into
`capstone_chunks_v2`, now the app's default (`PIPELINE_RAG_INDEX=qdrant:capstone_chunks_v2`); W7's `capstone_chunks`
stays as the rollback.

**Pipeline steps:**
1. Parse: PyMuPDF; headings recovered from font size (none of the 15 PDFs has bookmarks); 529 headings found
2. Check: fewer than 50 characters extracted → warn and skip (scanned-PDF trap; none in this corpus)
3. Chunk: W7's sentence-aware chunks (≤ 500 characters), each labelled with its `section_path`
4. Scrub PII: regex (email, phone, Singapore NRIC/FIN, obfuscated formats) → Presidio (`en_core_web_sm`; PERSON,
   EMAIL, PHONE, IBAN, CREDIT_CARD; score ≥ 0.6) → audit rules; typed placeholders such as `[PERSON]`
5. Enrich: the course's 9 fields plus page span, title, publisher, numeric year, PII flags
   (document facts from `data/corpus/metadata.json`)
6. Embed the scrubbed text (text-embedding-3-small) → 7. Upsert with payload indexes (source, publisher, doc_type,
   language, year, has_pii)

**Chunking:** structure-aware (cut at headings) was measured against sentence-aware with section labels and
**rejected**: document hit 16/18 vs 17/18, page hit 13/18 vs 15/18, accuracy 2.20 vs 2.70. Headings guessed from
fonts split short definitional pages into fragments (g001). Revisit if the corpus gains documents with real
heading structure (DOCX/HTML).

**PII policy (narrow):** only personal entities are detected. Presidio's defaults (LOCATION, ORGANIZATION,
DATE_TIME) would redact "Singapore", "MAS", "PDPC" and durations: the substance of this public corpus. Manual audit
of 10 random chunks plus a residual regex scan on every ingestion run (`docs/wk8-pii-audit.md`). Result: 761 flags in
371 of 5,230 chunks (7.1%), almost all fictional example people and bibliography authors; 0 residual emails/phones.

**Known gaps** (audit + `docs/adr/pii_stress_test_findings.md`): names in list or table lines without sentence
context; repeat mentions of a name not always redacted in the same chunk; phone formats Presidio scores below 0.6;
organisation-specific ID formats; full street addresses (no LOCATION). Acceptable for a public corpus; to revisit
before any confidential document is added.

**Data residency:**
- Embeddings computed by: OpenAI API (US)
- Vectors stored at: Qdrant Cloud, Google Cloud `australia-southeast1` (Sydney)
- LLM inference at: OpenAI API (US)
- App layer and source documents: this laptop (Singapore); the PDFs are public and stay out of the repo
- Cross-border flows: Singapore ↔ US (OpenAI) ↔ Australia (Qdrant). Only scrubbed chunk text and questions leave
  the machine.

**Rejected alternatives:**
- Structure-aware chunking as the default: measured worse on this corpus (above).
- Presidio's default entity list: destroys the corpus's key terms.
- Lowering Presidio's phone threshold to 0.4 / trimming punctuation before the PERSON rules: each fixed 1–2
  stress-test items but added 35 and 62 false redactions on the real corpus.
- The large spaCy model: 400 MB for recall the corpus doesn't need (almost no real PII); revisit for confidential data.
- Semantic chunking: an embedding per sentence, and Track A's demo split every sentence apart at the course threshold.

**Operational KPIs** (`docs/kpi/wk8-snapshot.md`): document hit 17/18, page hit 15/18 (unchanged from W7),
accuracy 2.50 (inside the ±0.25 noise; the same chunks scored 2.70 on NumPy), 0/18 unnecessary refusals,
$0.000164 per query, p50 3.28 s.

## 15. W9 — Hybrid retrieval + cross-encoder reranking (measured, not adopted as default)

> Drafted by Claude Code from the W9 runs — review and reword.

**Decision:** the retrieval stack below is built and selectable (`PIPELINE_RETRIEVAL`), but the app's default
**stays dense** (W8). On the 18 answerable golden questions it ties dense on precision@3 (15/18), is worse on
precision@5 (15 vs 17), MRR@10 (0.680 vs 0.778) and fully supported answers (7/17 vs 9/18), changed one answer from
right to wrong (g001), and adds 77 ms plus a PyTorch dependency. Rule agreed before measuring: switch only if it helps.

**Retrieval stack (as built):**
- BM25 library: rank-bm25 (BM25Okapi), built in memory over the served index's chunks (5,230; 0.11 s, plus ~1.9 s
  to read payloads from Qdrant)
- Tokenization: lowercase, hyphens and slashes kept inside tokens (W9 Day 1: keeps "FSM-N05", "26D" whole)
- Dense: text-embedding-3-small on `capstone_chunks_v2` (unchanged)
- Fusion: RRF, k = 60, 10 candidates per retriever, top 10 fused
- Reranker: cross-encoder/ms-marco-MiniLM-L-6-v2, local CPU, ~50 ms for 10 candidates; top 3 to the prompt
- Modes: dense (default) · bm25 · hybrid · dense_rerank · hybrid_rerank; a rerank mode without sentence-transformers
  stops the API at start-up (no silent fallback)

**Why it didn't help here:** dense already ranks the relevant chunk first for 12/18 questions; the golden questions
are long natural-language questions with no exact identifiers, BM25's strength; and BM25 brings in chunks that
*mention* a framework by name (reference lists, introductions), which the web-trained cross-encoder then ranks first.

**Rejected alternatives:**
- Hybrid + rerank as default: measured (above).
- HyDE query rewriting (Stretch): hit@3 12–15/18 vs 15/18, unstable between runs, worse on its target question,
  +3.15 s and +57% cost per query (`docs/wk9-query-rewrite-trial.md`).
- Cohere Rerank API: paid, sends chunks to another processor; the local model already shows the effect.
- Weighted score fusion: needs per-corpus weight tuning; RRF is tuning-free and was enough to measure the idea.
- Larger cross-encoder (L-12): the problem was which candidates reach the reranker, not its size.
- LlamaIndex: the stack is ~170 lines from scratch; revisit after W12.

**Operational KPIs** (`docs/kpi/wk9-snapshot.md`): dense default unchanged: doc hit 17/18, page hit 15/18,
accuracy 2.50 (W8 run), $0.000164 per query.

**Known gaps to revisit:**
- Lists split across chunks (g004, g006) and gold pages that are too narrow (g004, g006) or too broad (g001, g017):
  ingestion and evaluation work for W10–W11 (`docs/wk9-failure-analysis.md`).
- Hybrid may still help identifier-style questions ("section 26D"); the golden set has none. Add some before re-testing.
- A false-premise question (g017, "three elements" where there are four) is answered with three; a prompt guard
  is a candidate for W11.

## 16. W10 — Semantic cache + KB lifecycle (tombstones)



**Decisions:**
- **Layer 1, semantic cache:** in front of `/ask_batched` and `/ask` when retrieval is on (`PIPELINE_CACHE=on`).
  SQLite at `data/cache.db`, git-ignored: not `results.db` as the guide suggests, because that file is tracked
  in this public repo. Entries are typed (`answer` JSON vs `stream` text) and keep the passages they were built
  from, so a hit still shows its sources. NumPy scan: 0.4 ms at 20 entries, 57 ms at 10,000; move the cache into
  Qdrant only if it grows past ~10K entries.
- **Threshold 0.95 + identifier guard** (`PIPELINE_CACHE_GUARD=on`): a hit is served only if both questions carry the
  same digit-bearing identifiers (years, document numbers, codes). Measured: on this corpus, questions that differ
  only in such an identifier score 0.955–0.968 (3A vs 3C, FSM-N05 vs FSM-N06, 2026 vs 2025): 3/8 false hits at 0.95
  alone, **0/8 with the guard**. Real paraphrases score 0.87–0.97 and none were blocked. Chosen over 0.90 + guard
  (16/20 paraphrase hits, but a 0.04 margin over the closest words-only pair on just 8 pairs) and over 0.97 (no
  false hits, no paraphrase hits).
- **Layer 2, OpenAI prompt cache:** automatic, nothing to configure. System prompt + tool schema come first.
  The app's prompts average 666 tokens, below the 1,024-token minimum, so it does not fire today. Cached tokens
  are now read from `usage` and billed at the cached rate, so any saving will show. Not padding prompts to 1,024.
- **Layer 3, embeddings:** the question is embedded once per request and the vector serves the cache and dense
  retrieval; a miss costs the same single embedding as in W9.
- **Tombstones:** `deleted_at` (epoch float, indexed); the live filter is `IsEmptyCondition`, not `IsNullCondition`.
  On `capstone_chunks_v2` IsNull matched **0** of 5,230 live chunks, because fresh chunks have no `deleted_at` at all.
  It is applied inside `QdrantIndex.search` and `all_chunks`, so every retrieval mode (dense, BM25, hybrid, rerank) sees
  live chunks only; `include_deleted=True` is the audit escape hatch.
- **Update flow** (`scripts/update_document.py`): embed the new version → tombstone the old → insert (random UUID
  ids) → **clear the cache (default; `--keep-cache` must be explicit)** → append `docs/kb-changelog.md`.
  Embedding first keeps the window with no live chunks to one upsert. `--history` and `--restore` make every
  update reversible. A bulk re-ingest into a collection that has had updates is refused unless it recreates it.
- **kb_version** `2026-Q4` on every newly ingested chunk; bump on a re-index.

**Rejected alternatives:**
- `results.db` for the cache: tracked in git (above).
- 0.95 without a guard (the course default): 3/8 measured false hits. 0.97: 0/20 paraphrase hits.
- `IsNullCondition`: silently matches nothing on this collection. Setting `deleted_at: None` at ingestion to make it
  work is fragile, and `set_payload(deleted_at=None)` does not even store a null (it drops the key: W10 evidence).
- Hard delete on update: loses eval reproducibility and rollback.
- Point ids derived from chunk id + time: two updates in the same second collided and overwrote the tombstoned
  version (caught by `tests/test_tombstones.py`); random UUIDs instead.
- LLMLingua prompt compression (Stretch A): ~500 MB install; groundedness risk on regulatory text; prompts are
  already ~666 tokens.
- Cache-per-source invalidation: complex; clear-on-update is the safe default at this scale.

**Operational KPIs** (`docs/kpi/wk10-snapshot.md`): golden set cold → warm: p50 2.53 s → 0.24 s, p95 3.21 s → 0.30 s,
cost/query $0.000166 → $0.0000004 (−99.8 %), warm answers identical; paraphrases 3/20 hits, 0 false; hit@3 15/18
before and after a live update + rollback.

**Known gaps to revisit:**
- Words-only false hits ("Read" vs "Bash" action, 0.82 today) are not covered by the guard; build a larger
  near-miss set and a sampled replay check in the W11 harness, then reconsider 0.90 + guard.
- No TTL: a cached decline (or any answer) lives until the next document update clears the cache.
- All-or-nothing invalidation; per-source invalidation once hit rates are measured on real traffic.
- In BM25/hybrid modes a running API keeps its in-memory BM25 until restart after an update.

## 17. W11 — Evaluation as code: RAGAS, the 8-KPI dashboard, baseline thresholds



**Decisions:**
- **The four RAG metrics come from RAGAS 0.4.4** (faithfulness, answer relevance, context precision, context recall),
  judged by **gpt-4o** with text-embedding-3-small: the judge stays stronger than the gpt-4o-mini answerer (W5 rule).
  answer_relevancy runs at strictness 1 (one generated question per answer), set explicitly because the LangChain
  wrapper returned 1 of the 3 requested generations.
- **RAGAS runs in a separate venv** (`requirements-eval.txt`, `../.venvs/ragas-eval`): it brings langchain and openai
  3.72; the app runs openai 3.29. The app writes the rows (answer + the passages it used) to a local JSON file; the
  eval venv scores it; the app venv reports. No shared imports.
- **Task success (KPI #1) = the W5 judge**: accuracy ≥ 3 AND groundedness ≥ 3 (format never rescues).
- **KPI #3 is reported as unsupported-claim density** (1 − faithfulness), labelled a proxy.
- **Tool success and escalation are N/A** until W13 / W17, never 0.0.
- **Per-row results in `data/answers.db`, table `eval_results`** (committed), tagged by
  `kb_version = <collection>@<KB_VERSION>`. Not results.db: that file is the W2 batch store, and every eval run since
  W5 is in answers.db. Retrieved passage text stays local (`data/eval_rows/`, git-ignored).
- **One kb_version per run**, enforced: `compute_kpis` raises on a mixed run.
- **Quality runs bypass the cache.** The cache split is a separate pass (golden questions cached, paraphrases asked).
- **Thresholds from two live runs** on the 18 answerable questions: bar = lowest run − max(spread, 0.03), rounded
  down. faithfulness 0.68 · answer relevance 0.76 · context precision 0.40 · context recall 0.42 · task success 0.33.
  Recorded in `eval/thresholds.json` with the runs, kb_version, judge and RAGAS version.
- **Eval as code:** `eval/` joins pytest's testpaths. Offline (proxies, $0) on every commit; `EVAL_RUN=<label>`
  gates a new live run against the bars. Offline runs are never written to answers.db.

**Rejected alternatives:**
- ragas 0.1.x as the course code pins: incompatible with the current openai/langchain; 0.4.4 adapted instead.
- Installing ragas in the app venv: would change the app's packages.
- Own LLM-judge metrics without RAGAS: not RAGAS numbers; the course standardises on RAGAS.
- Thresholds of 0.30 (tutorial) or the course's healthy-system example (0.85/0.85/0.75/0.80): neither is anchored
  to this system's measured baseline; the first tests nothing, the second fails today.
- One baseline run: no measured noise for the margin.
- Including g019/g020 in the RAGAS bars: a correct decline scores 0.0 on faithfulness and relevance.

**Operational KPIs** (`docs/kpi/wk11-snapshot.md`): task success 0.40 / 0.40 (all 20), faithfulness 0.662 / 0.690,
context precision 0.396, cost $0.00017/query, p50 2.75–3.08 s, p95 3.3–3.5 s; eval cost ≈ $0.57 per run.

**Known gaps to revisit:**
- The W5 judge scores groundedness against the ideal answer, not the passages: g001 (correct from memory, faithfulness
  0.0) counts as a task success. Add a context-aware check to KPI #1 (the W6 citation-support judge) in W12.
- Retrieval is the binding constraint (precision 0.44, recall 0.47): improve it, then re-baseline and raise the bars.
- RAGAS misread one grounded answer (g014) and cannot score declines; keep the hand check of disagreements.
- The app's answers differ run to run (default temperature); consider temperature 0 for eval runs.

## 18. v2 (M2) — Phase 2 consolidated: retrieval, KB lifecycle, evaluation

> Drafted by Claude Code from the W6–W12 records — review and reword.

Phase 2 (W6–W12) is closed. Every decision below was measured on the 20-question golden set; the full reasoning is in
the week's section (and ADR 0003 for W7). This table is what DR #2 defends.

| Area | Decision (shipped) | Why (evidence) | Rejected (measured) | Section |
|---|---|---|---|---|
| Retrieval on/off | RAG over 15 public PDFs | accuracy 1.65 (no retrieval) → 2.55 (RAG) → 3.25 (oracle) | model-only answers | §12 |
| Embeddings | text-embedding-3-small (1,536 d) | page hit 15/18 at $0.02/M | 3-large (no gain, 6.5× price), local MiniLM (11–12/18) | §13, ADR 0003 |
| Vector store | Qdrant Cloud, cosine, HNSW ef 256 | parity 20/20 with exact search; ~106 ms | default ef (19/20), NumPy in-memory (no persistence) | §13 |
| Chunking | sentence-meta, ≤ 500 chars, metadata payload | 15/18; best judge accuracy (2.70 NumPy run) | fixed 500/50 (14/18), heading-split (13/18) | §14 |
| Ingestion | PyMuPDF + headings; PII scrubbed before embedding (narrow policy) | 761 flags in 371 chunks; retrieval unchanged | broad scrubbing (W8 decision: narrow policy, see §14) | §14 |
| Retrieval mode | **dense** | hit@3 15/18, MRR 0.778 | hybrid (RRF) 14/18; hybrid + rerank 15/18 but MRR 0.680 and g001 broke; HyDE unstable | §15 |
| Top-K | **k = 3** | W12: k = 5 fixed g011/g006, broke g001; task success +0.075 < the pre-set +0.10 | k = 5 (kept as a candidate: recall 0.47 → 0.66, cost +24 %) | §18 |
| Prompt / model | prompt v2, gpt-4o-mini, tool-called Answer with cited chunk ids | pairwise 001; $0.00017/query | prompt v1 (pairwise 001); other models (ADR 0002) | §6, ADR 0002 |
| Cache | semantic, SQLite, **0.95 + identifier guard**; evals bypass it | repeats −90 % latency, −99.8 % cost; look-alike false hits 3/8 → 0/8 | 0.95 alone; 0.97 (no paraphrase hits); results.db (tracked) | §16 |
| KB lifecycle | tombstones (`deleted_at`, IsEmptyCondition), update → clear cache, history + rollback, kb_version | live update + rollback, hit@3 unchanged | hard delete; IsNullCondition (matched 0 of 5,230) | §16 |
| Evaluation | RAGAS 0.4.4 (gpt-4o judge) in a separate venv + W5 judge for task success; eval_results in answers.db | 2 live baselines; noise ±0.02–0.04 | ragas in the app venv; own metrics; one baseline run | §17 |
| Thresholds | bar = lowest run − max(spread, 0.03), on 18 answerable: 0.68 / 0.76 / 0.40 / 0.42 / TS 0.33 | anchored to this system | 0.30 floor; the course's healthy-system example | §17 |
| KPIs | 8-KPI dashboard, kb_version-tagged; **KPI #4 = page hit@3** (canonical); tool success + escalation N/A | definition lock at M2 | context precision as KPI #4 (W11 stand-in) | §18 |
| Debugging | per-stage trace of the real pipeline (`scripts/trace_query.py`); 4-bucket taxonomy; 5-step runbook | g011 isolated in one trace | — | §18 |

**W12 decisions:**
- **KPI #4 is reconciled to its canonical definition**: correct chunk in top-K, measured as page hit@3 (15/18 = 0.83),
  as computed since W6. Context precision (0.44) stays a supporting metric. A definition change, not a quality change.
  Known limit: page-level matching over-counts split content (g011 counts as a hit; its answer chunk is at rank 4).
- **k stays 3.** k = 5 was tested by the W12 workflow on two live runs against a rule written before measuring
  (task success ≥ +0.10, no metric below its bar, cost < +50 %). Result: +0.075, all other metrics up, cost +24 %,
  g011 and g006 fixed, g001 broken (sub-principle headings pulled into the context). Rule not met → not adopted.
- **The debugging toolchain is part of the repo:** the offline drill (`scripts/debug_drill.py`), the live trace
  (`scripts/trace_query.py`), `docs/debugging/rag_failure_taxonomy.md`, `docs/runbooks/rag_debugging.md`, and
  `scripts/m2_check.py` (the course checker with its one-pager file-name bug fixed).

**Open trade-offs for Phase 3:**
- Retrieval is the binding constraint, by two causes: content split across chunks (g011) and right chunks outranked by
  look-alikes (g001). Next: keep lists with their lead-in / neighbour-chunk retrieval, then re-test k.
- KPI #1's judge checks groundedness against the ideal answer, not the passages (g001 at k = 3 counted as a success).
- 20 golden questions is a small base for decisions this close (k = 5 missed its bar by 0.025).

