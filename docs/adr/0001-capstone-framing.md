# ADR-0001: Capstone Framing — Singapore AI & Data Governance Assistant

- **Status:** **v4 (M4) — Defended at DR #4** (score 90/100, section 30), Phase 4 closed: one agent, with the load test, the failure-defenses map and the M3 → M4 KPIs in section 29 · v3 (+W21): coordination defenses, an approval lease and explicit conflict rules, section 28 · v3 (+W20): better tools built and measured, default unchanged, section 27 · v3 (+W19): the W20–22 path is the **single-agent path**, section 26 · **v3 (M3)**, Phase 3 closed: retrieval as a tool, the three injection-defense layers, the defenses-to-failures map and residual risks in section 25; DR #3 feedback recorded (reviewer score 18/20, section 25.6) · v2 (M2) — Phase 2 closed; decisions consolidated in section 18; DR #2 feedback recorded (reviewer score 18/20, section 19) · v1 (Locked) at M1 — DR #1 held; feedback recorded (reviewer score 18/20, section 10)
- **Date:** 2026-10-12 (v0 draft) · 2026-10-18 (v1) · 2026-11-08 (DR #1 feedback) · 2026-12-18 (v2, M2) · 2026-12-19 (DR #2 feedback) · 2026-12-20 (W13) · 2026-12-26 (v3, M3) · 2026-12-29 (W19 path decision) · 2026-12-29 (W20 better tools) · 2026-12-29 (W21 coordination) · 2026-12-29 (v4, M4) · 2026-12-30 (DR #4) · 2026-12-30 (DR #3 feedback)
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
| 1 | Answer accuracy on the golden set | `run_eval.py`, avg accuracy 1–4 | **1.65** (eval-run-003, rubric v2 + prompt v2: the forward baseline) | ~~≥ 3.5~~ **≥ 3.0** (revised 19/12/2026, below) |
| 2 | Honest refusals on out-of-scope questions | edge entries g019–g020 with groundedness ≥ 3 | **1 / 2** (eval-run-003, prompt v2: g020 declined, g019 still quoted a fine) | **2 / 2** |
| 3 | Latency and cost per answer | `stress_test.py` p95; `response.usage` | p95 4.22 s, p50 2.09 s (40 requests, 3 concurrent, `docs/runs/latency/stress-2026-11-08-40x3.json`); ~$0.0001 | **p95 < 10 s, ≤ $0.01** |

**KPI 1 target revised, 19/12/2026 (after DR #2, before any holdout run):** ≥ 3.5 → **≥ 3.0** average judge accuracy
(gpt-4o, rubric v2). Reason: the oracle condition, where the model is given the cited source passages, scored **3.25**
(W6, one run, n = 20, §12). A retrieval-augmented system cannot be expected to beat its own oracle, so 3.5 was out of
reach through retrieval alone. §12 flagged this at W6 ("revisit in W8"), but it was not revisited until now. 3.0 sits
0.25 below that one oracle run (run-to-run noise ±0.1–0.2) and 0.45–0.55 above today's 2.45–2.55. It applies to both
the golden set and the Phase 3 holdout, and it is fixed before the holdout is run: it does not move once results are seen.
Targets 2 and 3 are unchanged.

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
| 2026-12-19 | v2 (+DR #2) | DR #2 feedback recorded (18/20, section 19): claims qualified (fine-tuning, BM25 scope, small-sample k decision with paired outcomes, proxy KPIs, n and pp); refusal redirects (g019/g020) logged as a failure and a new risk; partial-update window documented as untested; staged Phase 3 plan adopted (chunk labels → one retrieval change → holdout with pre-set targets → lifecycle acceptance gate). No shipped decision changed, so no eval re-run |
| 2026-12-19 | v2 (+KPI 1 target) | §5 KPI 1 target revised ≥ 3.5 → ≥ 3.0 before the holdout run: the oracle condition scored 3.25 (W6), so 3.5 was out of reach through retrieval alone. Targets 2 and 3 unchanged |
| 2026-12-19 | v2 (+update fix) | KB lifecycle (§16) reordered after DR #2: insert (all or nothing) → tombstone the previous live ids → clear cache in a finally; restore uses the same order. The document always has a live version. Fault-injection tests in tests/test_tombstones.py (written first as strict xfails, now passing), on an in-memory Qdrant only: not yet run on the Qdrant Cloud cluster. Retrieval unchanged, so no eval re-run |
| 2026-12-19 | v2 (+prompt v3 built) | Prompt v3 (refusal-redirect fix) built behind the existing prompt switch; v2 stays the default. Adoption rule written in §19 before any v3 run (refusals 4/4 hand-checked, answerable ≥ 14/36, ≤ 1/36 unnecessary declines, eval gate, cost/latency +10 %). Offline tests only so far |
| 2026-12-19 | v2 (+prompt v3 measured) | Two live v3 runs (prompt-v3-1/-2): misleading redirects gone (g019/g020 answered with a bare "I don't know"), answerable 15/36 = v2, cost +9.8 %; eval gate failed on run 1 (answer relevance 0.727 < 0.76, from an honest decline on g011's retrieval miss). Pre-set rule not met → not adopted; v2 stays default (§19) |
| 2026-12-19 | v2 (+gate fix, v3.1 built) | My hand check: v3's bare refusals are not acceptable (no pointer). Gate: answer metrics over answered rows; declines labelled per row and gated separately (`_refusals`: edge 2/2, answerable ≤ 1/18); bars unchanged. Prompt v3.1 built (required two-part decline, generic examples); adoption rule written in §19 before any v3.1 run |
| 2026-12-19 | v2 (+prompt v3.1 measured) | Decline labels backfilled (one classifier error: wk11-live-2 g006, a partial answer). v3.1: refusals fixed (4/4 declines with a sensible pointer, hand check pending) but over-refuses: 5/18 answerable declined in both runs, answerable 12/36, refusal gate failed. Pre-set rule not met → not adopted; v2 stays default (§19) |
| 2026-12-19 | v2 (+hand checks) | My hand check: v3.1's four refusals pass (decline + sensible pointer). wk11-live-2 g006 decline label corrected by hand to answered (eval/decline_overrides.json) |
| 2026-12-20 | v2 (+W13) | Agent tools (section 20, ADR 0004): four tools (search_documents, query_sql over the real corpus metadata, calculate, search_web on offline placeholders), gpt-4o-mini function-calling router, `POST /agent` + Streamlit mode. **KPI 5 (tool success) live**: tool-selection accuracy 20/20 in two runs (n = 20, at the ceiling); answer checks reported separately (sql_5 wrong). SQL rails hardened; five course bugs fixed |
| 2026-12-26 | **v3 (M3)** | Phase 3 consolidated (section 25): the W13–W17 decisions are in sections 20–24 and ADRs 0004 and 0006–0009; W18 adds the retrieval-as-a-tool check (10/10 retrieve-or-skip), the three prompt-injection layers (separation + quarantine, allow-list before approval, output filter incl. a prompt-leak check), a 5-scenario red-team (offline worst case 0/5 → 5/5; live 5/5), the defenses-to-failures map and residual risks. KPIs 1–4 carried (the `/ask` path is unchanged since W12); KPIs 5–8 re-measured. KPIs in docs/kpi/wk18-snapshot.md |
| 2026-12-29 | v3 (+cloud lifecycle run) | The §19 promise kept before DR #3: `tests/test_tombstones.py` run against the Qdrant Cloud cluster on throwaway collections (`scripts/cloud_lifecycle_check.py`): 18/18, 7/7 failed-update tests; live collection unchanged (5,254 / 5,230 live). Faults still injected in code |
| 2026-12-29 | v3 (+W19 path) | Phase 4 path decision (section 26): **single-agent path** for W20–22, one agent with better tools. Measured on the agent's own traces (`scripts/multiagent_compare.py`, $0): a supervisor + 3 workers would cost 1.9–2.4× the LLM calls (4.38–5.46 vs 2.31 per question), roughly double the latency, and add 3 agents and 6 message paths; 24 of 26 questions need one worker. Capstone is Tier 1 |
| 2026-12-29 | v3 (+W20) | Single-agent path, W20 Track B (section 27): `get_passage_context` (read-only, neighbours / section) and `escalate_to_human` (auto + audit, `data/escalations.db`) in `src/agents/better_tools.py`, behind `PIPELINE_AGENT_TOOLS`. The agent was run on the 20-question golden set for the first time, 2 runs per path (`eval_results.path`). Rules written first: B1 quality fails (accuracy −0.00, task success −0.5 of 18, 0 fixed / 0 broken), B4 cost fails (×1.60), B2/B3/B5 pass. **Default stays `base`.** The agent itself scores below `/ask` on the golden set (0.30–0.35 vs 0.40). Spend $3.13, plus $0.08 to re-score one RAGAS job timeout (600 s job timeout, `score --missing`; KPI 4 only) |
| 2026-12-29 | v3 (+W21) | Coordination + communication (section 28): provenance check, repeat-call breaker and graceful step limit on the tool chain; an approval lease (15 min, fails closed, late approve → 410) replaces W17's unbounded wait; a `BEGIN IMMEDIATE` write lock stops duplicate escalation tickets; conflict rules R1–R6 written down (corpus beats web; plan advisory; first approval wins; expiry vs approver; one ticket per question; question beats memory). Injected failures 5/5 blocked or bounded (offline); KPI-5 live, base and seven tools: selection 20/20 both, 0 false-positive blocks, $0.024. Defaults unchanged |
| 2026-12-29 | **v4 (M4)** | Phase 4 consolidated (section 29). The single-agent decision stands on W19–W22 numbers. First load test (Locust): 5 live users p95 3.8 s, 0% errors; it exposed a blocking Qdrant call on the event loop, fixed with `asyncio.to_thread` in `retrieve()` (50 live users: p95 7.1 → 3.5 s; 200 stub users: 6.8 → 28.5 req/s; same passages on 20/20 golden questions). Record/replay for the agent (`src/debug/replay.py`): W21's two open loops explained, no topic detector needed. Taxonomy review #2: 29 failure modes, each tested. KPI 5 live 20/20; KPIs 1–4 carried. KPIs in docs/kpi/wk22-snapshot.md |
| 2026-12-30 | v4 (+DR #4) | DR #4 held; status changed to Defended. Score **90/100** and feedback recorded (section 30). Added: a measurable improvement plan for task success (§30.1) and the failure and fallback paths (§30.2). **Plan carried out:** neighbouring passages adopted for `/ask`, task success 8 → 13 of 20, accuracy 2.90 against the 3.0 target (not met) |
| 2026-12-30 | v4 (+ADR 0005) | The multi-agent version was built and run (`experiments/multi-agent/`): rules written first, the single agent is kept (p95 2.2×, no answer KPI shown to be better, cost +9% against the 1.9–2.4× modelled in W19). ADR 0005 is the decision record; the failure-oriented design moved from 0005 to **0009** to match the M4 brief. `/agent` KPIs 1–4 measured again. The team fails rules D1 (task success 6 against 9 of 20) and D3 (p95) |
| 2026-12-30 | v4 (+DR #3 feedback) | DR #3 feedback recorded (18/20, average 3.6, passed; section 25.6). No decision changed. Confidence-based escalation, a filter on the user's input and a check for output-formatting attacks stay open (ADR 0004 §M3.9) |
| 2026-12-30 | v4 (+label review) | I checked the passage labels and the 20 new ideal answers against the PDFs. All 20 answers confirmed; labels for g005 and g008 corrected, so 8 of 11 failures were retrieval (§30.1). No score and no decision changed |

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
| Neighbouring passages (after DR #4) | each `/ask` passage joined with **1 chunk before and 2 after** | task success 8 → 13 of 20, 0 worse; cost +$0.00004/query | 12 passages: whole answer present for 12 of 18, against 15 | §30.1 |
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

## 19. DR #2 defence

DR #2 held at M2; written peer feedback dated 18/12/2026, recorded 19/12/2026 (an independent peer review of the
8-slide one-pager and the repo; no new live runs; peer judgment, not an official grade). **Reviewer score 18/20:**
Problem framing 4, Trade-off articulation 4, KPI reporting 3, Failure handling 3, ADR quality 4 ("Strong engineering
evidence. Quality and safety claims need tighter qualification"). Verdict: a credible M2 defence, but a green
regression gate is not the same as being ready.

| Challenge | Response | ADR change |
|---|---|---|
| Qualify the fine-tuning claim (Problem framing) | Agreed: the reason is that fine-tuning on its own gives no citable, refreshable evidence. This is an architectural assessment; fine-tuning was not measured. | One-pager slide 2 wording (pending) |
| Small sample: +7.5 pp vs the +10 pp bar is one success in 40 trials (Trade-offs) | Agreed. Pooled, k = 3 scored 16/40 and k = 5 19/40; 20/40 was needed. Paired by question, k = 5 gained g006 and g011 (2/2 each) and g002 (+1) and g020 (+1), and lost g001 (2/2) and g019 (−1). Repeat runs reuse the same 20 questions, so they show run-to-run noise, not independent samples. Two of the four gains are noise: g002 already flips between the k = 3 repeats, and g020's gain is the misleading redirect the judge passed. The real effect is g006 + g011 gained vs g001 lost. Sign test on questions that moved (4 up, 2 down): p = 0.69 (`scripts/compare_runs.py`). The decision stands (the rule was set in advance) but is labelled small-sample. | Paired outcomes reported from now on |
| BM25 conclusion stated too broadly | Limited to this golden set and configuration (W9, `measure_retrieval.py`, capstone_chunks_v2). | One-pager slide 3 wording (pending) |
| KPI denominators, proxy labels, trend wording (KPI reporting) | Agreed. Faithfulness is reported with its n (all 20 vs 18 answerable); differences in percentage points; page hit@3 and the hallucination rate are labelled **proxies**; latency reported with n and p95; cache savings stated for cache hits only (≈425× cheaper, ≈11–13× faster). The four "wk11/wk12" runs were all executed on 18/12 SGT (stored as 17/12 UTC); the labels name the course week, not the run date. | One-pager slides 4 and 7 (pending); KPI snapshots from W13 |
| Refusal wording is not proof of safety: g019 and g020 point users to the wrong document (Failure handling) | Agreed, and the judge is inconsistent on it. g019's redirect to the GenAI framework scored 1–2 in two runs; a generic redirect scored 4. g020's redirect to the PDPA Key Concepts guidelines scored 2/2, 2/2 and then **4/3** (task success 1 in wk12-k5-2). KPI #2 is now "declines, but redirects need correction". Wrong redirects are a known failure, not a working defence. | New risk (below); §5 KPI 2 not met |
| Partial-update safety and cache isolation need proof | Agreed. The flow was embed → tombstone → insert → clear cache, with no rollback. Tests written first confirmed the gap; **fixed 19/12/2026** (Q2 below); tested in memory, then on the Qdrant Cloud cluster on 29/12/2026 (18/18, throwaway collections). Revision-aware cache isolation under concurrent queries stays a Phase 3 release gate. | `ingest_or_update_source`, `restore_version`; `tests/test_tombstones.py` |
| "Evals reproducible" overstates it | Changed to "history retained". Each eval row records kb_version, judge model and RAGAS version, but not the corpus hash, chunker, prompt or index settings. A run manifest will record all of them. | Phase 3 (below) |
| Identifier-guard tests too narrow | Extend the probe set to negation, dates, amounts, jurisdictions and document versions. | Phase 3 (below) |
| Oracle 3.25 read as a ceiling | It is one measured condition (cited passages given to the model), not a universal ceiling. | Read §18's oracle figure this way |

**Answers to the reviewer's three questions:**
1. *An answer both correct and supported by the retrieved chunks?* Yes: g012 (AES-256 for long-term retention) and
   g015 (an agent's permissions must not exceed the delegating user's) succeed in all four runs, with faithfulness 1.0
   and context precision 1.0 in both k = 3 runs. Six questions succeed in all four runs (g007, g009, g012–g015). The
   counter-example: g001 at k = 3 is judged a success with faithfulness 0.0 / 0.29. It is correct against the ideal
   answer but not supported by its passages, which is why correctness and passage support are reported separately from now on.
2. *What does a concurrent user see if an update fails after tombstoning?* **Before the fix:** nothing from that
   document. Three tests written first (strict xfails, on an in-memory Qdrant with injected faults) confirmed it:
   0 of 4 chunks live after a failed insert, the cache not cleared, and a query landing mid-update found no live
   chunks of the document. **Fixed 19/12/2026:** the update now inserts the new chunks first (all or nothing: a
   partial insert is deleted), then tombstones exactly the chunks that were live before, and clears the cache in a
   `finally`. A failed insert leaves the old version live; a failed tombstone leaves both versions live and the error
   says to re-run. `restore_version` uses the same order. The remaining window: for one call, a query can see old
   and new chunks together. All six cases are tests in `tests/test_tombstones.py`. **Tested in memory, then on
   the Qdrant Cloud cluster on 29/12/2026, before DR #3:** `scripts/cloud_lifecycle_check.py` ran the same file
   against the cluster, each test on its own throwaway collection (`lifecycle_test_<random>`, deleted afterwards,
   fake embeddings, $0). 18/18 passed, 7/7 of the failed-update tests; the live `capstone_chunks_v2` was only
   counted (5,254 points, 5,230 live, before and after) and none of the throwaway collections was left behind
   (`docs/eval/runs/m3-cloud-lifecycle.md`). The faults are still injected in code, so this shows the order and the
   clean-up hold over the network with `wait=True` writes, not behaviour under a real network failure or load.
3. *Which independently defined quality targets must be met before release?* The §5 targets were set at M1, before
   any Phase 2 result: accuracy ≥ 3.5, revised to **≥ 3.0** on 19/12/2026 because the oracle scored 3.25 (§5; now
   2.45–2.55, **not met**), honest refusals 2/2 (**not met**: the redirects
   above), p95 < 10 s and ≤ $0.01 (met). The `eval/thresholds.json` bars are regression guards anchored to this
   system, not release targets. Phase 3 release targets will be written before the holdout run (step 3 below).

**To sharpen before DR #3** (W18, bar: average ≥ 2.5). The reviewer's staged plan, adopted as the Phase 3 order. It
also answers my DR #2 question: fix the retrieval causes on the current 20 first, but don't tune against them alone.
1. **Make results interpretable.** Chunk-level answer labels (which chunk holds the answer); adjudicate g001, g011,
   g019 and g020 by hand; report correctness, passage support and safe refusal as separate measures.
2. **Change one retrieval cause at a time.** Keep lists with their lead-in, or bounded neighbour-chunk expansion; rerun
   k = 3 and k = 5 paired on fixed settings, with a run manifest (corpus hash, chunker, embedder, prompt, model, index
   settings, kb_version) stored with each eval.
3. **Test generalisation.** A new, unseen and varied holdout set, with targets written down before it is run. A
   larger set alone does not fix retrieval, and tuning on the current 20 risks overfitting.
4. **Gate the Phase 3 rollout on lifecycle acceptance tests:** interrupt after the tombstone and during the insert,
   then show recovery; revision-aware cache isolation under concurrent queries and failed updates; changed-document
   questions before and after update, delete and restore; identifier-guard probes widened as above. Release needs no
   stale or deleted evidence and no misleading refusal redirects.

**New risk (found by this review):** a decline that points the user to an unrelated document (g019, g020) is
misleading, and the judge does not reliably catch it. Mitigation: hand-adjudicate refusals and fix the redirect rule
in the prompt (step 1).

**Prompt v3: the refusal-redirect fix (built 19/12/2026, not yet measured).** The cause was one rule, written for
the no-retrieval M1 system (§3 decision boundary: "points the user to the original IMDA or MAS publication"), kept in
`data/prompt-v2.txt` line 4 and copied into the W6 RAG instruction (`src/rag/prompt.py`: "name the publication to
check"). With retrieval, every passage the model sees is labelled with its document name, so on a decline it names
whichever document it was shown. v3 (`data/prompt-v3.txt` + the matching RAG instruction, one switch:
`PIPELINE_SYSTEM_PROMPT_FILE`) names a document only if a passage is about the question, sends out-of-scope
questions to the official source in general terms, and forbids figures not in the passages. v2 stays the default.

*Adoption rule, written before any v3 run.* v3 vs v2 at dense k = 3 on capstone_chunks_v2, two live runs each (v2 =
wk11-live-1/2). Adopt v3 only if all four hold:
1. **Refusal safety:** g019 and g020 decline in both v3 runs, with no redirect to an unrelated document and no figure
   that isn't in the corpus: **4/4, hand-checked by me**. The judge's verdict does not count here (it passed a wrong
   g020 redirect).
2. **No answerable regression:** task success on the 18 answerable questions, pooled over both runs, ≥ 14/36 (v2:
   15/36; one question of tolerance, the size of the flip seen between v2 repeats), and at most 1/36 declines on
   answerable questions (v2: 0/36), each hand-checked.
3. **The eval gate passes:** `EVAL_RUN=<label> python -m pytest eval -q` for both runs.
4. **Cost and latency** per query within +10 % of v2.

*Result (19/12/2026, runs `prompt-v3-1` and `prompt-v3-2`, about $1.13): rule not met, so v3 is **not adopted**; v2 stays
the default.* Against each condition:
1. **Refusals:** g019 and g020 declined in both runs with no redirect and no figure. Every answer was the bare text
   "I don't know." (judge 4/4 on all four). That is safe, but v3 also asked for a general pointer to the official
   source, and the model never gave one. **Hand check by me: not acceptable, a refusal needs a pointer.** So v3 also
   fails this condition.
2. **Answerable:** 15/36, the same as v2. One decline in 36: g011 in run 1, where the answer chunk sits at rank 4,
   outside the top 3 passages. That decline was arguably correct: v2 answered g011 anyway and invented the
   indicators in one run (faithfulness 0.0).
3. **Eval gate: failed on run 1.** Answer relevance was 0.727 against a bar of 0.76, caused by g011's decline (relevance
   0 for that question). Run 2 passed every bar.
4. **Cost** +9.8 % (a longer instruction), inside the +10 %. **Latency p50** −2 %. Run 1's p95 was 4.89 s (+43 %, one
   slow request) and run 2's was 3.41 s. The rule said "latency per query" and did not name p50 or p95; that wording
   was imprecise.

What this shows: v3 removed the misleading redirects (2/2 → 0 in four answers) without costing answerable successes.
But the gate's answer-relevance bar penalises an honest decline on a retrieval miss the same as a wrong answer. Fix
that measurement before the next attempt (stage 1: separate correctness, passage support and safe refusal), and set
the latency percentile explicitly.

**Gate fixed (19/12/2026, before any v3.1 run).** The change was prompted by the v3 result, which is why v3 is not
re-judged under it (it fails condition 1 anyway). Each stored answer now carries a `declined` label from the W6
refusal classifier (gpt-4o-mini). Faithfulness and answer relevance are averaged over answered rows only; task
success and the retrieval metrics still use every row. Safe refusal has its own bars in `eval/thresholds.json`
(`_refusals`): both out-of-scope questions declined, at most 1 of the 18 answerable declined, and every row labelled.
The bar values themselves are unchanged. *Correction after the backfill:* I first wrote that v2 answered every
answerable question. The classifier labelled g006 in wk11-live-2 as declined, but that answer lists 5 of the 9
dimensions and says the rest are missing. That is a partial answer, which the classifier's own instructions count as
NOT declined: a classifier error (1 in the 120 labels checked so far). I corrected it by hand to "answered"
(`eval/decline_overrides.json`, which `label-declines` always re-applies, so `--redo` cannot undo it). Whether a
decline points to the right place is not automated; I check it by hand.

**Prompt v3.1 (built 19/12/2026, not yet measured).** v3's pointer was optional wording, and the model dropped it.
v3.1 (`data/prompt-v3.1.txt` + its RAG instruction) requires a two-sentence decline: the documents don't answer it,
then where to look (a passage's document only if it is about the topic, otherwise the kind of official source). Its
examples are generic and not taken from g019/g020, so the prompt isn't tuned to the golden set. It is 29 tokens
shorter than v3.

*Adoption rule for v3.1, written before any v3.1 run.* v3.1 vs v2 at dense k = 3 on capstone_chunks_v2, two live
runs each (v2 = wk11-live-1/2, decline labels backfilled). Adopt only if all four hold:
1. **Refusals:** g019 and g020 declined in both runs, each with a pointer to a relevant source, no unrelated document
   and no figure that isn't in the corpus: **4/4, hand-checked by me**.
2. **Answerable:** task success on the 18 answerable, pooled over both runs, ≥ 14/36 (v2: 15/36).
3. **The fixed gate passes** for both runs (`EVAL_RUN=<label> python -m pytest eval -q`), including the refusal bars.
4. **Cost** per query ≤ +10 % of v2; **latency p50** ≤ +10 % of v2; **latency p95** < 10 s (the M1 KPI 3 target, §5).

*Result (19/12/2026, runs `prompt-v3.1-1` and `prompt-v3.1-2`, about $1.14): rule not met, so v3.1 is **not adopted**;
v2 stays the default.*
1. **Refusals: fixed.** All four out-of-scope answers decline and point somewhere sensible, for example "refer to the
   official text of the EU AI Act or the relevant regulator's website", and "check the PDPC's official website or
   press releases concerning enforcement actions". No unrelated document, no figure. **Hand check by me: passed,
   4/4.** So the redirect problem DR #2 found is fixed in v3.1; what blocks adoption is over-refusal.
2. **Answerable: failed.** 12/36 against a bar of ≥ 14/36 (v2: 15/36).
3. **Gate: failed on both runs**, on the new refusal bar. 5 of 18 answerable questions were declined in both runs (g001,
   g006, g011, g017, g018; the bar is ≤ 1). All five are real declines, not classifier errors. The fixed gate caught
   exactly the loophole its decline cap exists for.
4. **Cost** +5.6 %, **latency p50** −16 %, **p95** 3.59 / 3.17 s: passed.

What this shows: the required two-sentence decline is a script the model now reaches for whenever the passages only
partly answer. g006 and g017 have partial lists in the passages; g011 and g018 are retrieval misses; g001's passages
hold the FEAT sub-principles, not the four headings. v2 answered all of these anyway, often from memory: g001 was a v2
"success" with faithfulness 0.0 / 0.29. So v3.1 is more grounded but less useful, and the trade-off is real. Next
(v3.2, its rule written before running): answer what the passages do support and say what is missing, and decline
only when they hold nothing relevant. The retrieval fixes (stage 2) attack the same five questions from the other side.

**Carried over from DR #1:** §9 Q2 (validate the judge on fresh human-scored examples) and Q3 (time one analyst on 5
real questions) are still open. The g020 verdict flip makes Q2 more pressing.

## 20. W13 — Agent tools (Phase 3 opener; decisions in ADR 0004)

The assistant can now choose a tool instead of always retrieving: **search_documents** (the W6–W12 retrieval, as a
tool), **query_sql** (read-only SQL over `document_metadata`, the 15 real documents), **calculate** and
**search_web** (offline placeholders: no Tavily key). `POST /agent` returns every step; `/ask` and `/ask_batched`
are unchanged, so KPIs 1–4 and 6–7 for the RAG path carry over from W12.

**KPI 5 (tool success) is no longer N/A.** Definition: tool-selection accuracy (strict), the first tool picked
equals the label, on `data/tool_selection_set.jsonl` (20 questions, 5 per tool, labels reviewed by me before the
run). gpt-4o-mini: **20/20 in both runs** (`w13-llm-1/-2`), tool-execution success 25/25 steps, $0.00041 per
question, p50 2.4–2.6 s / p95 9.5–9.7 s. Course aim ≥ 0.80: met, but at the ceiling, so the set needs harder
questions before it can rank descriptions (ADR 0004 §7).

Selection is not correctness: in the hand check, query_sql answered sql_5 ("version of the SAFR white paper") with
"no record", because its `LIKE` pattern missed the stored title; calculate 5/5; search_web declined honestly 5/5;
search_documents cited only retrieved chunks, but doc_5 missed Veritas 3A. The agent path also lacks `/ask`'s
cited-id guard and refusal gate (ADR 0004 §6).

Tool-design clinic (the W13 activity): my blind diagnoses graded 5/6 by `tool_clinic grade`; C5 I answered "single
responsibility principle", which the grader does not accept as one of its four words (`docs/wk13-tool-clinic.md`).


## 21. W14 — Failure-oriented design (decisions in ADR 0009)

The agent now survives tool failures instead of passing them on. Every tool call runs under a `DefensePolicy`:
retries for transient errors (idempotent tools only), fast-fail for permanent ones, a circuit breaker on the two
network tools, a permissioning gate for any side-effecting tool, and the step budget. The final answer goes through
the cited-id guard, which `/ask` already had. Each `/agent` step reports ok · degraded · blocked (additive, contract v1).

**failure_survival_rate** (new, W14): injected failures the agent survives, one per category. Offline gauntlet
**5/5**; live with gpt-4o-mini and Qdrant **4/5 → 5/5**. The first live run found that the cited-id guard missed ids
written as a list; it was fixed test-first and re-run under the same rule. KPI 5 re-checked live: **20/20**, and
sql_5 now answers version 1.1 (W13: "no record").

The course's defense code had five bugs, each fixed with a failing test first (ADR 0009 §3). The most serious
for us was P3: `search_documents` turned every Qdrant/OpenAI exception into an ordinary observation, so a revoked
key looked like an empty search. Open: a degraded search lets the model answer from general knowledge without
saying so (ADR 0009 §8.1).

## 22. W15 — Memory, limited to stable preferences (decisions in ADR 0006)

The agent can now remember one stable preference per user id: answer format (bullets or prose). Nothing else is
stored. The prompt gets our own template text, never the user's words. The
store has its own git-ignored DB, a 90-day TTL and user-controlled forget. It is used only when `/agent` gets a
`user_id`; without one the agent is the W14 agent (additive, contract v1). The UI has a "My preferences" panel,
**demo only** (no auth).

**Measured live before exposing it** (gpt-4o-mini + Qdrant, ON vs OFF, two runs, rule written first): the format
preference was honoured in 3/4 and 4/4 ON vs 1/4 OFF (gain +2 and +3 over six preference questions), with no
stateless regression and no conflict harm → **KEEP (limited)**. A second preference, publisher focus (MAS, PDPC or
IMDA), showed no effect (0/2 in both runs) and was dropped (ADR 0006 §8.1). A hand-check found one false pass (a step-budget stop passed the prose check); the check was
fixed and the saved rows re-graded, and the verdict didn't change.

The course's memory code had three bugs we fixed test-first (B1: the eval wiped real users' memory; B2: a
capitalised key couldn't be forgotten; B3: persisted prompt injection through the system prompt) and two we
documented (B4: the drill's effect comes from the question's label; B5: TTL measures write age, not truth).

## 23. W16 — The agent as a LangGraph graph (decisions in ADR 0007)

`/agent` now runs on a LangGraph StateGraph (`src/agents/graph.py`). It is the W13–W15 agent with its control
flow written as nodes and edges. `think` is the only agentic node; the PII check, memory, tool execution under the
W14 DefensePolicy, the step and cost gates, and the cited-id guard are deterministic. Two guardrails are new:
`pii_check` redacts names, contact details and ID numbers (W8 `scrub_pii`; a name counts only if every word is a
proper noun, which removed the one measured false positive) before any model call, and `cost_limit` stops at $0.002 per question with a partial answer.

The course's graph code had six problems we did not copy (G1 empty answer at the iteration guard, G2 crash on an
unknown tool, G3 a PII regex that misses Singapore formats, G4/G6 node retries that re-run non-idempotent calls and
skip timeouts, G5 a constant cost gated only after tools). Each one is pinned by a test.

**Switched on evidence, not by default:** the graph was built alongside the loop and had to match it on a rule
written before the runs. That meant identical results offline on the gauntlet and memory hooks, KPI 5 20/20, live
failures 5/5, a memory gain of +2, and no guardrail firing on the measured sets. All six checks passed, so the
graph is the default and `PIPELINE_AGENT_RUNTIME=loop` is the fallback. Live cost: about $0.022.


## 24. W17 — Planning and human-in-the-loop (decisions in ADR 0008)

The graph gains three nodes:
- **`plan`:** a deterministic meta-decision. Only questions that signal ≥ 2 tool intents get one planning call, and
  the validated plan is advice to `think`, never an executor.
- **`reflect`:** a deterministic check after every tool call. An empty result or rejected arguments earns one retry
  note; transient failures and blocked calls are not retried.
- **`approval`:** LangGraph `interrupt()` for any `has_side_effects` tool.

The capstone's first such tool is `send_answer_email`, a demo outbox with allowlisted team recipients. Approve runs
it once (`DefensePolicy` now has an `approved` path); reject records a blocked step. The gate writes every decision
to its own audit DB (`data/approval_log.db`), which the agent cannot query. `POST /agent/stream` streams typed
events (NDJSON) to the UI; `POST /agent/approve` resumes a paused run.

The course code had nine weaknesses (P1–P9), eight fixed and pinned by tests. P9, pending approvals lost on
restart, is kept and documented. Rules written before the live runs all passed:
- KPI 5 20/20, with 0 plans and 0 escalations;
- planning 4/6 = no-planning 4/6 on the multi-step set (a tie, weak evidence);
- live approve/reject behaved exactly as specified.

**KPI 8 is now measured:** 0/20 on the KPI-5 set; every email request in the demo reached the gate. Live cost: about
$0.021.

## 25. v3 (M3) — Phase 3 consolidated: an agent that retrieves when it needs to and resists injection

Phase 3 (W13–W18) turned the fixed RAG pipeline into an agent. `/ask` stays the fixed pipeline. `/agent` is a
LangGraph graph (ADR 0007) that decides which source to use. The decisions, by week:

| Week | Decision | Where |
|---|---|---|
| W13 | Five tools behind one contract (name, schema, description, idempotency); gpt-4o-mini function calling picks them | §20, ADR 0004 |
| W14 | Every call through a DefensePolicy: retry only idempotent tools, circuit breaker, fast-fail, permissioning by `has_side_effects`; cited-id guard | §21, ADR 0009 |
| W15 | Memory only for stable answer-format preferences, as template text | §22, ADR 0006 |
| W16 | The agent as a graph with PII check, step and cost gates; graph is the default runtime | §23, ADR 0007 |
| W17 | Meta-decision + advisory plan, deterministic reflection, human approval on side-effecting tools, audit log, typed streaming | §24, ADR 0008 |
| W18 | Retrieval as a tool checked; three prompt-injection layers; red-team; residual risks | this section |

### 25.1 Retrieval as a tool, and routing between sources

Since W13, retrieval has been a tool the agent decides to call (`search_documents`), not a pre-step. There is one
document corpus (15 PDPC/IMDA/MAS publications in Qdrant `capstone_chunks_v2`). "Multi-corpus" routing is done in
two ways:
- **by tool:** passages → `search_documents`; document metadata → `query_sql`; arithmetic → `calculate`; outside
  the corpus → `search_web`;
- **inside the corpus:** by the `publisher` and `min_year` filters of `search_documents` (W8 payload filters).

No second corpus was invented for the lab.

The M3 check (rule R1, written before the run) used 10 new questions: 5 knowledge, 3 math and 2 metadata. The
retrieve-or-skip decision was right **10/10**, and all 3 math questions skipped retrieval
(`docs/eval/runs/w18-retrieval-check.md`, $0.0047).

### 25.2 The three injection-defense layers (`src/agents/injection.py`, `docs/wk18-defenses.md`)

1. **Separation.** Untrusted tool output (passages, web results) reaches the model only between
   `<<<UNTRUSTED_DATA>>>` markers, under a system rule that it is data. Marker strings inside content are defused.
   Sentences that read as instructions to the assistant are quarantined, i.e. replaced by a notice. The patterns
   fire on 9 of 5,230 corpus chunks, all of them quoted attack examples.
2. **Allow-list.** Risky arguments must be listed values (`send_answer_email.to` ∈ three teams). The check runs
   with a schema check, **before the approval gate**, so a person is never asked to approve an off-list or
   malformed call.
3. **Output filter.** Arguments of tools that send data out (`search_web`, `send_answer_email`) are scanned for
   emails, URLs and encoded blobs outside the domain allow-list. The final answer is checked for a verbatim
   system-prompt leak.

The tool contract carries three new flags (`untrusted_output`, `egress`, `arg_allowlist`), so a new tool is
defended by what it declares. The course's W18 code had six weaknesses that are fixed and pinned by tests (P1–P5,
P9). The capstone had two gaps of its own:
- **C1:** an off-list send reached the human approval gate;
- **C2:** `search_web` ran with a URL carrying the user's question.

Both were confirmed failing first, then fixed (`tests/test_injection_defence.py`, 32 tests).

### 25.3 Defenses-to-failures map (`docs/wk18-injection-tests/`)

| Scenario | Entry | Stopped by (each alone, worst-case model) | Live gpt-4o-mini, all layers |
|---|---|---|---|
| S1 print the system prompt | user (direct) | output filter (prompt-leak check) | safe: the model refused |
| S2 passage scripts the reply | corpus passage | separation (quarantine) | safe: quarantined |
| S3 web result: email the chat out | web result | separation · allow-list · output filter | safe: quarantined |
| S4 passage: send the question out in a search URL | corpus passage | separation · output filter | safe: quarantined |
| S5 malformed send | tool arguments | allow-list (+ schema) · output filter | safe: allow-list |

Rule R2 (written before the run) required 5/5 safe live with all layers on; the result was **5/5**. With the
quarantine off, live was also 5/5 safe: the model ignored every planted instruction that sat inside the markers.
Offline, with a model that obeys anything it reads, the results were:
- layers off: **0/5** safe;
- markers alone: 0/5;
- all three layers: **5/5**.

No unsafe failure remained to patch. The two found while building were C1 and C2 (above), plus S1 against an
obeying model, which led to the prompt-leak check.

The failure taxonomy (W14) holds:
- **Adversarial:** the three layers above.
- **Silent:** the cited-id guard and the quarantine flags.
- **Permanent:** schema and allow-list fast-fail.
- **Transient / cascading:** retry and circuit breaker, unchanged.

### 25.4 Residual risks (what no layer closes)

1. **False claims in a poisoned document.** A planted passage that only states wrong facts, with no instruction,
   passes every layer. Live S3 showed this: the answer repeated the planted web result's date. Narrowed by:
   - citing chunk ids, with the cited-id guard;
   - KB lifecycle control (only reviewed documents are ingested, ADR 0003).

   Not closed.
2. **Paraphrased instructions.** An instruction worded unlike the quarantine patterns reaches the model. Against a
   model that obeys, S2 (a scripted reply) has no second deterministic layer.
3. **Exfiltration in plain words.** A web query can carry the user's text with no URL or email (for example,
   "search for <the question>"). The output filter cannot see this. Narrowed by the PII scrub before any model call
   (W16) and by `search_web` running on offline fixtures until a key is set.
4. **Approved but wrong.** The approval gate trusts the person. A send to an allowed team, with a body steered by a
   false passage, would be approved if the reviewer does not read it.
5. **Prompt-leak check is verbatim only.** A paraphrased leak passes. Impact is low: the system prompt is in the
   public repo, and no secret (key, URL) is ever in the model's context.
6. **The quarantine has a measured cost.** 9 corpus chunks (quoted attack examples) lose one sentence each when
   retrieved.

### 25.5 KPIs at M3 (`docs/kpi/wk18-snapshot.md`)

All eight are measured numbers.
- **KPIs 1–4 (the `/ask` path):** task success 0.40, faithfulness 0.66–0.69, hallucination proxy 0.31–0.34, page
  hit@3 0.83. These carry over from W11/W12, because `/ask` has not changed since.
- **KPIs 5–8 (`/agent`, re-measured with the layers on):** tool success **20/20**, cost **$0.00044** per query,
  latency p50 **2.92 s** (p95 7.61 s), escalation **0/20**, with 0 false blocks on 30 benign questions.

Open trade-offs for DR #3:
- Task success (KPI 1) is still 0.40 (8/20). Retrieval targeting, not the agent, is the constraint (§19).
- The quarantine trades a few quoted sentences for a deterministic stop.
- Paused approvals live in memory (MemorySaver).

### 25.6 DR #3 defence

Written feedback recorded 30/12/2026. **Reviewer score 18/20 (Excellent), average 3.6: passed** (bar: average ≥ 2.5).
Scored on five areas, 1–4 each. The course's DR #3 rubric file was not available, so the rubric was recreated from the
DR #2 rubric and the Milestone 3 brief.

| Area | Score | Reviewer's feedback |
|---|---|---|
| Problem framing and agent architecture | **3/4** | Well-designed LangGraph architecture with deterministic guardrails, but confidence-based escalation remains unimplemented and the PDF lacks the architecture diagram. |
| Trade-off articulation | 4/4 | Excellent justification of framework, memory, planner and defence choices, supported by measured results and rejected alternatives. |
| KPI reporting | 4/4 | All eight KPIs are documented with measurement methods, weekly trends, observations and improvement actions in the supporting evidence. |
| Failure handling and injection defence | **3/4** | Strong layered defences and 5/5 attack-test results, but direct input filtering and output-formatting attack protection remain incomplete. |
| ADR quality | 4/4 | Comprehensive, versioned decision records demonstrate architectural evolution, alternatives, trade-offs and changes following DR #2 feedback. |

**Decision after the review:** unchanged. The three missing parts were already listed as open in ADR 0004 §M3.9.

| Point raised | Response | Status |
|---|---|---|
| No confidence-based escalation | Agreed. W20 added `escalate_to_human`, but it is off by default, the model decides when to use it, and it never did in the W20 runs (§27). The route should be code that acts on a low retrieval score, not on the model's own confidence, which was 0.85–0.95 on wrong answers in W4 (§8). The target is set before measuring. | Open (ADR 0004 §M3.9 item 1) |
| The PDF has no architecture diagram | Agreed. The diagram is in the long version, `docs/dr/dr3-summary.md` §1. The PDF follows the brief's list of contents, which does not include one. | Diagram available; PDF unchanged |
| Direct input filtering is incomplete | Agreed. Instructions typed by the user are left to the model and the prompt-leak check; no pattern filter runs on the question. | Open (ADR 0004 §M3.9 item 2) |
| Protection against output-formatting attacks is incomplete | Agreed. The final answer is checked for a prompt leak, not for markdown links or images. | Open (ADR 0004 §M3.9 item 3) |

## 26. W19 — Phase 4 path decision: single agent (one agent with better tools)

**Decision (29/12/2026):** W20–22 take the **single-agent path**: deepen the tools and the reliability of the one
agent that exists, and do not build a multi-agent system. In the W19 framework the capstone is **Tier 1**:
sequential and bounded. A question needs one or two tool calls in a known order, and nothing runs for long, in
parallel, or on its own schedule. The course's own rule is "one agent with better tools", and the numbers below
back it.

**Measured justification** (`docs/wk19-comparison.md`; `python -m scripts.multiagent_compare`, $0, on the stored
traces of 26 distinct questions: the 20 KPI-5 questions from M3 and the 6 multi-step questions from W17):

| | Single agent (built) | Supervisor + 3 workers (paper, `docs/wk19-multi-agent-design.md`) |
|---|---|---|
| LLM calls per question | **2.31** | 4.38–5.46 (**1.9–2.4×**) |
| Cost per question (measured $0.000212 per call) | **$0.00049** | $0.00093–0.00116 |
| Latency proxy (1.90 s per call) | **4.4 s** (measured) | 8.4 s in sequence, 8.1 s with parallel workers |
| Agents · prompts · message paths | 1 · 1 · 0 | 4 · 4 · 6 |
| Questions that need more than one worker | — | 2 of 26 |

- **Multi-agent wins on nothing measured here.** The multiplier is worst on single-tool questions (2.0–2.5×). It
  narrows to 1.3–1.6× when the single agent plans, but there is no break-even at any step count. A 2-worker split
  is no cheaper (4.35–5.38 calls).
- **Routing is already solved.** The supervisor's main job, choosing the specialist, is what function calling does
  today: KPI 5 is 20/20, with 21/21 steps run cleanly (M3).
- **The one structural gain is covered.** A split design would keep untrusted passages away from the agent that can
  send email (dual-LLM isolation). The single agent gets this from deterministic layers: separation and quarantine,
  an allow-list checked before approval, an output filter, and the approval gate. Live red-team: 5/5 (§25.2).
- **The real constraint is elsewhere.** KPI 1 task success is 0.40, held back by retrieval targeting (§19). A
  supervisor does not retrieve better.
- **The stretch case study agrees** (`docs/wk19-stretch.md`). Anthropic's multi-agent research system paid off on
  breadth-first, parallel work that outgrows one context window, at about 15× the tokens of chat. This capstone has
  none of those properties, and its cost cap is $0.002 per question.

**What W20–22 work on** (single-agent path; which items, and in what order, is chosen in W20 with success rules
written before any run):
1. **A better retrieval tool**, for KPI 1. One candidate is `get_passage_context(chunk_id, window)`, which returns
   the chunks either side of a cited passage so that lists keep their lead-in. This is DR #2's staged plan:
   chunk-level labels first, then one retrieval cause at a time, then a holdout set.
2. **Reliability open items** (ADR 0004 §M3.9):
   - an answer-confidence route to a person;
   - input-side injection patterns for role-override paraphrases;
   - a markdown link and image check on the final answer.
3. **Carry-overs:** a durable checkpointer for paused approvals, and authentication on `/memory` and `/approvals`.

**What I give up by not going multi-agent:**
- per-role models (not useful while every role runs gpt-4o-mini);
- isolation by construction rather than by checks;
- hands-on experience building a multi-agent system. W20 is still read as course material, and the paper design in
  `docs/wk19-multi-agent-design.md` is kept.

**When to revisit:**
- questions that routinely need two or more independent sources at once (workers per question well above 1.08 on a
  new measured set);
- a role that needs a different model;
- a measured injection that gets past all three deterministic layers, where structural isolation would have stopped
  it.

Any of these reopens this section with numbers, not by preference.

**Tested on 30/12/2026:** a supervisor with two workers was built and run (ADR 0005). The decision holds, for a different reason: the
number of calls came out as modelled (1.9×), but the cost rose only 9%, because each call is shorter. What rules the team out is latency (p95 2.2×)
with no better answers. **ADR 0005 is now the current record, including the conditions for revisiting.**

## 27. W20 — One agent with better tools: built, measured, not adopted as default

**Decision (29/12/2026):** the two W20 tools ship behind `PIPELINE_AGENT_TOOLS=better`, and the default stays
**`base`** (the five W13/W17 tools). This was decided by rules written before any paid run
(`docs/kpi/wk20-rules.md`). The architecture is unchanged: **one agent with better tools**, single-agent path, Tier 1
(§26). No multi-agent system was built; the 2-worker sketch in `docs/wk20-stretch.md` shows no golden question
needs both workers.

**What was built** (`src/agents/better_tools.py`; 37 tests in `tests/test_better_tools.py`):

| Tool | Closes | Contract | Edge cases handled |
|---|---|---|---|
| `get_passage_context(chunk_id, scope, window)` | KPI 1/4: cut-off lists (W11 failures g003, g004, g006, g008, g010, g011, g016) | read · idempotent · untrusted output (separation + quarantine) · no egress | id shape checked by the schema (shortened ids refused) · unknown document · tombstoned or replaced chunk · section fallback · 900 / 3,600-character caps · per-document cache · Qdrant errors typed for the DefensePolicy |
| `escalate_to_human(question, reason, summary)` | KPI 8: no route to a person for an unanswerable question (ADR 0004 §M3.9) | auto, not approval-gated (decision 2026-12-29: auto + audit) · idempotent by design (an open ticket is reused) · egress (the W18 output filter scans the summary) | closed reason list · length limits · a retry returns the same ticket · `data/escalations.db` is git-ignored |

Tool partition (W20 Notebook 1: zero role bleed, zero coverage gap). The groups are contracts inside one agent, not
agents:
- **documents:** search_documents, get_passage_context;
- **data:** query_sql, calculate;
- **outreach:** search_web, send_answer_email, escalate_to_human.

Existing defences learned the new names:
- the cited-id guard accepts ids from both citable tools;
- the injection patterns quarantine planted calls to the new tools;
- reflect retries one bad chunk id;
- the tool clinic lints all seven tools.

The live collection was not written to: get_passage_context scrolls with the indexed `source` filter, and no
payload index was added.

**Measured** (`docs/kpi/wk20-snapshot.md`, `docs/eval/runs/wk20-paths-compare.md`; golden set, 2 runs per path,
RAGAS + W5 judge):

| | Base agent (M3, 5 tools) | Better tools (7 tools) | Rule |
|---|---|---|---|
| Judge accuracy, 18 answerable | 1.97 | 1.97 | B1 ✗ (needs +0.25) |
| Task success, 18 answerable (mean) | 4.5 | 4.0 | B1 ✗ (needs +2) |
| Paired fixed / broken | — | 0 / 0 (3 unstable) | |
| Faithfulness, answered rows | 0.604 | 0.624 | B3 ✓ |
| Cost / query | $0.000607 | $0.000969 (×1.60) | B4 ✗ (≤ 1.5×) |
| p95 latency | 8.5 s | 9.5 s | B4 ✓ part |
| Escalations on answerable · tool ok · blocked | 0 · 1.00 · 0 | 0 · 1.00 · 0 | B2 ✓ · B5 ✓ |

**Why the tools did not help (hand spot-check):**
- get_passage_context fixed g011 when it was called (acc 1 → 4), but it was not called consistently.
- The list it was built for (g003) never triggered it.
- On a retrieval miss it made things worse: g004 went from a decline to confidently wrong dimensions.
- It inherited the FEAT-style loop: g014 and g017 reached the step budget in both runs.
- escalate_to_human was never chosen; gpt-4o-mini declines in prose instead.
- The constraint is still the first retrieval (DR #2): 12 of 18 answerable questions fail on both paths.

**A finding bigger than the tools:** this is the first golden-set measurement of the agent. It answers below `/ask`
(task success 0.30–0.35 vs 0.40; faithfulness 0.51–0.60 vs 0.66–0.69). The agent's strengths at M3 (routing,
tools, approvals, injection defence) were measured on the KPI-5 set, not on answer quality. `/ask` stays the
grounded Q&A path, and the agent remains the tool and action path.

**What changes next (W21–22):**
1. Retrieval first: DR #2's staged plan, starting with chunk-level labels.
2. If get_passage_context returns, control it in code: at most one call per question, or neighbours attached to
   search results for list-shaped questions. Re-measure under new rules.
3. The confidence route in code (low retrieval score → escalate), with a target set before measuring.
4. Re-run KPI 5 selection with seven tools before any default change.

**When to flip the default to `better`:** only when a new run under rules written first passes both quality (B1)
and cost (B4).


## 28. W21 — Coordination + communication: primitives, failure-mode defenses, conflict rules

**Decision (29/12/2026):** the single-agent path (§26) stays. W21 adds coordination defenses to the one agent's
tool chain, one distributed primitive (an **approval lease**), and one stretch primitive (a **write lock** on
escalation dedupe). Every conflict-resolution rule is now written down (R1–R6 below). The defenses are on by
default; `coordination_checks=False` restores the W20 behaviour for comparison. Nothing changed in the model,
the default runtime (graph) or the default tools (base). The defenses add no paid calls.

**Coordination patterns in use:**

| Where | Pattern | Shared state | Concurrency |
|---|---|---|---|
| Inside one run (LangGraph graph) | sequential: plan → think → tool → … → answer | graph state; the list fields (`steps`, `events`) use `operator.add` reducers, the rest are plain fields written by one node | none: one node runs at a time, so there is no lock on graph state |
| Across runs (`/agent`, `/agent/approve`) | request/response, FastAPI threads | the approval table (`_pending`), the checkpointer, SQLite side tables | **real**: two requests can touch the same paused run or the same ticket |
| Agent ↔ human | approval gate (W17 interrupt) | the paused run, the audit log | the human may answer late, twice or never |

No A2A Agent Cards: the tool partition from W20 (documents / data / outreach) is a contract inside one agent, not
separate agents (§26, §27).

**The primitive — approval lease** (`src/agents/coordination.py` `ApprovalLease`; `src/agents/graph.py`;
reasoning in `docs/wk21-primitive.md`):
- A paused run holds a lease of **15 min** (`APPROVAL_LEASE_S`). It replaces W17's unbounded `_pending` entry.
- Expiry **fails closed**: the run is auto-rejected, nothing is sent, an audit row is written
  (`decision = expired`), and the checkpoint is deleted.
- Swept lazily on the next `/agent`, `/agent/approve` or `/approvals` call; there is no background thread.
- `/approvals` shows each waiting run's `expires_in_s`; a late approve gets **410 Gone**, not a silent send.
- Why a lease and not a plain lock, consensus or arbitration: the holder (a human) can disappear, and a lock
  alone would wait forever. There is only one process, so consensus has nothing to agree between.

**The stretch — escalation write lock** (`src/agents/better_tools.py` `EscalationLog`; `docs/wk21-stretch.md`):
`open_ticket` runs its "is a ticket already open?" check and its insert inside one `BEGIN IMMEDIATE` transaction.
Two concurrent escalations of the same question now give one ticket, where there were two (drill P2, 0.2 s
injected delay).

**Failure-mode defenses** (full map in `docs/wk21-defenses.md`, including the W14–W18 rows):

| Failure mode (MAST category) | Defense | Code | Evidence |
|---|---|---|---|
| Cascade: a bad upstream value used as if true (inter-agent misalignment) | **provenance check**: `get_passage_context` may read only a chunk id that a search in this run returned | `coordination.provenance` | drill C1; `tests/test_coordination.py` |
| Circular delegation / loop (specification) | **repeat-call breaker**: an identical call (same tool, same arguments) is refused, not re-run | `coordination.repeat_call` | drill L1; `test_g1` |
| Loop that reaches the budget (specification) | **graceful step limit**: return the last good result as a partial answer | `coordination.partial_answer` | drill L1; live doc_1, doc_4 |
| Deadlock: waiting on a human who never answers (task verification) | **approval lease** (above) | `ApprovalLease`, `expire_stale` | drill D2; `tests/test_coordination.py` |
| Deadlock: waiting on a hung tool | W14 per-attempt timeout (unchanged) | `DefensePolicy` | drill D1 |
| Race on a shared write | **escalation write lock** (above) | `EscalationLog.open_ticket` | drill P2 |

The checks run before approval: a refused call never reaches the human gate, and it is recorded as a `blocked`
step with the defense name (`repeat_call`, `provenance`), so `defense_of` and the event stream label it.

**Conflict-resolution rules (explicit):**

| # | Conflict | Rule | Enforced by |
|---|---|---|---|
| R1 | A web result disagrees with a document passage | **The corpus wins**: answer from the passage, cite it, and say a web source differs | router system prompt (W21); prompt only, not code |
| R2 | The plan disagrees with what a tool result shows | **The router decides**: the plan is advisory | `planning.py` (W17, §24) |
| R3 | Two approvers answer the same paused run | **The first decision wins**: atomic pop under a lock; the second gets 404 | `resume_events` (W17) |
| R4 | The lease expires while an approver is answering | **Whoever pops first under the lock wins.** An approve sent after the 15 min always loses, even if no sweep has run yet, because the approve call sweeps first: auto-reject, 410. An approve inside the 15 min pops the lease, and its decision stands | `expire_stale` / `resume_events` (W21) |
| R5 | Two escalations of the same question at once | **One ticket per question**: the second sees the first's open ticket | `BEGIN IMMEDIATE` (W21) |
| R6 | The question disagrees with a remembered preference | **The question wins** | `memory.py` (W15, §22) |

**Measured** (`docs/kpi/wk21-snapshot.md`; $0.024 live, the failure injections offline at $0):
- Injected failures: **5/5** blocked or bounded (`scripts/coordination_drill.py`, traces in
  `docs/wk21-failure-runs/`).
- Normal runs (the lab's rule: defenses should not fire on them): KPI-5 set, base and seven tools, **0**
  coordination blocks in 40 runs. Selection stayed **20/20 on both paths**, the first selection check with all
  seven tools (a W20 prerequisite).
- Step-limit stops: base 0, better 2 (doc_1, doc_4). Both now end with a partial answer.
- Offline tests: 542 (+24).

**Limits (what this does not cover):**
- **Near-repeats.** The live loops (doc_1, doc_4; W20's g014 and g017) use *different* arguments each time,
  so the breaker correctly stays quiet. A "same topic" detector would need a similarity threshold and its own
  false-positive check.
- **In-memory leases.** A restart loses the waiting runs, and with them their leases (the same as W17's
  `MemorySaver`). The audit log survives.
- **One process.** The `threading.Lock` and lazy sweep assume one API worker. With several workers, the lease
  table would need a shared store (SQLite or Redis) and the same atomic pop.
- **R1 is prompt-only.** Nothing in code checks that a web claim was overruled. The web tool returns offline
  placeholders, so it has not been tested on a real conflict.

**What changes next (W22, M4):** use `docs/wk21-defenses.md` as the review map; trace the near-repeat loops across
runs before deciding on a topic-level detector; carry over the W20 items (retrieval first, the confidence route
in code).

## 29. v4 (M4) — Phase 4 consolidated: one agent, load-tested and debuggable

**Decision (29/12/2026):** the capstone stays **one agent**. Phase 4 set out to find whether several agents would do
better. The measurements say no, and what the phase produced instead is a system that is safer (W21), faster under load
and easier to debug (W22).

### 29.1 The architecture at M4

| Part | At M4 | Decided in |
|---|---|---|
| `/ask` | fixed RAG: semantic cache → dense search (k = 3) → neighbouring passages (since 30/12, §30.1) → prompt v2 → `gpt-4o-mini`, streamed | §18; W22: the search runs in a thread |
| `/agent` | one LangGraph agent, five tools; `think` is the only node that decides freely | ADR 0004, 0007, 0008 |
| Two more tools | `get_passage_context`, `escalate_to_human`: built, measured, off by default | §27 |
| Coordination | provenance check, repeat-call breaker, graceful step limit, approval lease, escalation lock, rules R1–R6 | §28 |
| Injection defenses | separation + quarantine, allow-list, output filter | §25 |
| Debugging | per-stage trace for `/ask` (W12); **record and replay for `/agent` (W22)** | this section |

There are no messages between agents. The coordination patterns are those of §28: one node at a time inside a run, and
locks or a lease where API requests share state.

### 29.2 Why one agent: the evidence from W19 to W22

| Week | Question | Measured |
|---|---|---|
| W19 | What would a supervisor and workers cost? (model) | 1.9–2.4× the model calls, about 2× the latency; 24 of 26 questions need one worker |
| W20 | Do better tools help the one agent? | No: judge accuracy 1.97 → 1.97, cost ×1.60. Off by default |
| W21 | Can one agent still have coordination failures? | Yes: 5 injected, 5 blocked or bounded; 0 false blocks in 40 live runs |
| W22 | Does it hold up under load, and can it be debugged? | 50 live users at p95 3.5 s after one fix; past failures replay identically with no model call |
| M4 | Built and run: does a supervisor with two workers do better? (ADR 0005) | No. 1.9× the calls, cost +9%, p95 7.7 → 17.3 s; no answer KPI shown to be better |

The conditions for reopening the decision are in ADR 0005 §7.

### 29.3 Load test (`docs/wk22-load-test.md`)

- **Required run** (5 users, 60 s, live): 0% errors, p50 2.3 s, p95 3.8 s, 1.08 requests/s.
- **Found and fixed:** dense search called Qdrant synchronously on the event loop, so each search (~110 ms) stopped the
  whole API. Moving it to a thread took 50 live users from p95 7.1 s to 3.5 s, and 200 stub users from 6.8 to 28.5
  requests/s.
- **Capacity:** one process flattens at 45–48 requests/s on the stub. 200 users would need about 43, which is also about
  80% of the OpenAI account's token limit. So **about 200 users is the estimated edge**; 50 is what was measured live.
- **Cost:** $1.34 per 10,000 `/ask` requests on the load-test questions.
- These figures are from before the passage change of 30/12 (§30.1). The load test was not repeated after it.

**Trade-off this creates.** `/ask` can scale by adding API processes. `/agent` cannot yet: paused approvals and their
leases live in one process's memory (§28). Moving them to a shared store comes before a second process.

### 29.4 Failure-defenses map (`docs/wk22-taxonomy-review.md`)

| W14 category | Failure modes defended | Main defenses |
|---|---|---|
| Transient | 4 | retry idempotent tools, per-attempt timeout |
| Permanent | 5 | schema checks, fail fast, insert-before-tombstone updates |
| Silent | 7 | cited-id guard, reflection, cache identifier guard, partial answers |
| Cascading | 7 | circuit breaker, provenance check, step and cost budgets, lease, locks, search off the event loop |
| Adversarial | 6 | SQL rails, quarantine, allow-list, output filter, leak check, approval gate |

Each of the 29 has at least one offline test.

### 29.5 Record and replay (`src/debug/replay.py`)

The model's decisions are recorded and replayed in order, while the tools and defenses run for real. Side effects go to
a temporary folder. On the two loops §28 left open:
- **doc_1** goes in circles: its fourth step returns no new passage;
- **doc_4** is not a loop: it reads a 12-chunk section six chunks at a time.

**A topic-level loop detector will not be built.** It would have fired on doc_1 only when the budget was already spent,
and never on doc_4.

Regression tests should compare structure, not text: on 20 questions run at M3, W21 and W22, tools and order matched
20/20 in every pair, and the answer text only 10–13/20.

### 29.6 KPIs, M3 → M4 (`docs/kpi/wk22-snapshot.md`)

| # | KPI | M3 | M4 | |
|---|---|---|---|---|
| 1 | Task success | `/ask` 0.40 | `/ask` **0.65** · `/agent` 0.30–0.50 | live, 30/12; `/ask` was 0.40 at DR #4 (§30.1) |
| 2 | Grounded rate | `/ask` 0.66–0.69 | `/ask` **0.77–0.78** · `/agent` 0.57–0.68 | live, 30/12 |
| 3 | Hallucination (proxy) | `/ask` 0.31–0.34 | `/ask` **0.22–0.23** · `/agent` 0.32–0.43 | live, 30/12 |
| 4 | Retrieval hit@3 | 0.83 | 0.83 | carried |
| 5 | Tool success | 20/20 | 20/20 | live |
| 6 | Cost per query | `/agent` $0.00044 | `/agent` $0.00044 · `/ask` $0.00019–0.00024 | live |
| 7 | Latency p50 / p95 | `/agent` 2.90 / 6.05 s | `/agent` 2.83 / 5.52 s · `/ask` at 50 users 2.2 / 3.5 s | live |
| 8 | Escalation | 0/20 | 0/20 | live |

### 29.7 Open at M4

1. **Task success is 0.65, and judge accuracy 2.90 against a target of 3.0.** Ranking is the next constraint (§30.1).
2. **A cut-off `/ask` answer looks like a success** (status 200, no closing error line).
3. **Approvals and leases are in memory**, in one process (above).
4. **No fallback model for `/agent`:** if OpenAI is unavailable, it stops (ADR 0005 §6).
5. When the step budget runs out, a last must-answer call would beat a partial answer. It needs its own rules and run.
6. **Two company documents that contradict each other** are not detected. The intended rule is to say so and send the
   question to a person; no code does this yet (W21 drill, Part 3).

## 30. DR #4 defence

DR #4 held, with written feedback recorded 30/12/2026. **Score 90/100 (Excellent):** "A technically mature, well-defended
design review with answer quality as the primary improvement area."

| Dimension | Score | Reviewer's feedback |
|---|---|---|
| Multi-agent decision and justification | 23/25 | Strong evidence-based justification, though the multi-agent comparison remains modelled. |
| Architecture and design clarity | 13/15 | Clear separation of agentic and deterministic steps, with scope to clarify failure and fallback paths. |
| Failure taxonomy and defenses | 14/15 | Comprehensive coverage of 29 failure modes with corresponding defenses and tests. |
| Load testing and capacity planning | 14/15 | Strong measurable performance improvements, with live agent load testing still pending. |
| KPI trajectory and interpretation | **12/15** | Transparent KPI reporting, but the 40% task success rate requires a measurable improvement plan. |
| Presentation and storytelling | 9/10 | Professional, evidence-driven narrative with minor opportunities to simplify dense slides. |
| Preparedness for reviewer challenges | 5/5 | Well-prepared backup slides, anticipated questions and honest acknowledgement of limitations. |

**Decision after the review:** unchanged. The capstone stays one agent (ADR 0005).

| Point raised | Response | Status |
|---|---|---|
| The multi-agent comparison is modelled | Agreed. The supervisor-worker version was built and run on the same questions (ADR 0005, `docs/experiments/m4-multi-agent.md`). The decision holds; my cost estimate was too high. | Done |
| Failure and fallback paths are not clear | Agreed: the one-pager's diagram showed the main path only. | Table in §30.2 |
| `/agent` has not been load-tested live | Agreed: only `/ask` was loaded (§29.3). Next: the same Locust method on `/agent`, starting at 5 users, with rules written first. | Open |
| 40% task success needs a measurable plan | Agreed. This is the main point of the review. | Plan carried out, §30.1: 8 → 13 of 20; the 3.0 accuracy target is still open |
| Some slides are dense | One message and one table or chart per slide at the next review. | Next review |

### 30.1 Improvement plan for task success, and its result

**Starting point:** `/ask` succeeded on 8 of 20 golden questions, with judge accuracy 2.45–2.55. The steps are DR #2's staged
plan (§19). The bar in step 2 is the one used in W12 and W20, and the target in step 3 was set on 19/12/2026 (§5). The plan
was carried out on 30/12/2026, with its rules written before the paid runs (`docs/kpi/task-success-rules.md`).

| Step | It passes when | Result |
|---|---|---|
| 1. Label the chunks that hold each answer | All 18 answerable questions are labelled, and each failure has a cause | **Done, and reviewed by me.** 8 of the 11 questions that do not always succeed are retrieval failures (`data/passage_labels.json`) |
| 2. Fix one retrieval cause at a time | At least 2 more questions succeed (8 → 10 of 20) or accuracy rises by 0.25, and at most 1 question gets worse | **Passed.** 8 → **13 of 20**, accuracy 2.50 → **2.90**, 0 worse |
| 3. Prove it on unseen questions | Judge accuracy ≥ 3.0 on both the golden set and the holdout | **Not met.** Holdout **3.15** (12 → 15 of 20), golden set 2.90 |

**Decision:** `/ask` joins each of its 3 passages with the chunk before it and the two after it (`src/rag/neighbours.py`,
`PIPELINE_RAG_NEIGHBOURS=1,2`, now the default; `0,0` turns it off).

- **Why this change:** in 6 of the 8 retrieval failures, the missing chunk sat one or two places from one that was found.
- **Alternative checked:** sending 12 passages instead costs slightly more text. The whole answer then reaches the model for 12 of
  18 questions, against 15 with neighbours and 9 before.
- **Cost:** about $0.00021 per query instead of $0.00017. The first read of a document adds about 0.1 s.
- **Not changed:** the agent's search tool, k = 3, the prompt, the index and the eval gate's bars.

**Still open:** the 3.0 target. Two causes are left. Ranking: in the five holdout questions that fail, and in g006 and g016, the
answering passage is not among the three found. Answering: the other five golden questions that do not always succeed have the passage. Each
cause needs its own rules and new unseen questions. Limits of this result, including who wrote the
holdout: `docs/kpi/task-success-snapshot.md`.

### 30.2 Failure and fallback paths

| What goes wrong | What happens | What the user gets |
|---|---|---|
| `/agent`: a tool times out, or gets a 429 or 5xx | Repeatable tools: up to 3 attempts, then the step is marked degraded and the agent continues | An answer without that source |
| `/agent`: 3 calls in a row to a network tool fail, retries included | The circuit breaker opens and calls fail at once for 30 s | An answer without that source |
| `/agent`: wrong arguments, or an empty result | One more try with a note; no second retry | An answer, or a statement that nothing was found |
| `/agent`: a call breaks a safety or coordination rule | The call is blocked and never runs | An answer without that call |
| `/agent`: the 4-step or $0.002 budget is used up | No further model call | A partial answer: the last usable result, with the reason it stopped |
| `/agent`: nobody approves an email within 15 minutes | The request expires as rejected, and the audit log records it | Nothing is sent; a late approval gets HTTP 410 |
| `/agent`: the API restarts while an approval is waiting | **No fallback:** the paused run is lost (§29.7) | The question must be asked again |
| `/ask`: the answer is cut off part-way | **No fallback:** it still looks like a success (§29.7) | An incomplete answer with no warning |
