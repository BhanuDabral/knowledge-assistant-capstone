# W9 Failure Analysis

> Drafted by Claude Code from the W9 runs — review and reword.

5 questions where the W9 stack (`hybrid_rerank`) still fails or is weakest. Root-cause categories (activity):
retrieval / reranker / generation / question / corpus. Evidence: `scripts/measure_retrieval.py` (ranks per mode,
`docs/wk9-precision-delta.md`), the `wk9-hybrid-rerank` and `wk8-qdrant` evals in `data/answers.db`, and a scan of
every chunk of the gold document for the answer text (ranks in dense / BM25 top-300, and where the cross-encoder
puts it when given every gold-page chunk plus the dense top 10).

Only 3 questions have hit@3 = 0 (g004, g006, g008), so two more were chosen from the lowest-ranked and the most
instructive: g017 (relevant page at rank 3) and g001 (the hybrid + rerank run answered it wrongly).

---

## Question 1 (id: g004)

**Question:** What are the four main dimensions of the Model AI Governance Framework for Agentic AI?

**Gold source:** `Mgf for Agentic AI (atx Release) July 2026.pdf`, pp. 3–4 (executive summary)

**Top-3 retrieved (hybrid_rerank):**
1. MGF Agentic AI p.13, "The four dimensions" section heading (`p13:c73`) · rerank 10.20 · dense #1, BM25 #2
2. MindForge Operationalisation Handbook p.131, conclusion · rerank 8.94
3. MGF Agentic AI p.13–14, "Enable end-user responsibility…" (`p13:c79`) · rerank 8.53 · BM25 only

**LLM answer:** "1. Assess and bound the risks upfront. 2. Make humans meaningfully accountable. 3. Enable end-user
responsibility. 4. Address new concerns arising from agentic AI." (W8 dense: "…3. Ensure ongoing monitoring and
evaluation. 4. Foster transparent communications.") Accuracy 2 in both runs.

**Was the gold chunk in candidates (pre-rerank)?** Yes: gold-page chunks at dense #4 and #8.
**Was it in the top 3 after rerank?** No, but an *answer-bearing* chunk was: p.13 is the framework's own
"Four dimensions" section, at #1.

**LLM answer quality given retrieved chunks:** Wrong in part: dimensions 3–4 are partly invented.

**Root cause: retrieval (chunk boundary)**, with a gold-label note.

**Why:** The four dimensions are a list spread over consecutive chunks (`c73`–`c79`); the top chunk is the list's
heading and first items, so the model filled in the rest instead of saying it didn't know. The page "miss" itself
is a label issue: p.13 states the answer as well as pp.3–4.

**Proposed fix:** keep list sections together at ingestion (merge a heading with the list items that follow it, up
to ~1,000 characters), and add pp.13–14 to g004's gold pages. Prompt: "if the passages list only part of a set,
say which items are missing" (generation guard).

**Confidence in diagnosis:** High.

---

## Question 2 (id: g006)

**Question:** What are the nine ecosystem dimensions established in the Model AI Governance Framework for
Generative AI (2024)?

**Gold source:** `Model-AI-Governance-Framework-for-Generative-AI-19-June-2024.pdf`, p.2

**Top-3 retrieved (hybrid_rerank):**
1. Starter Kit p.100, "Future Work and Resources" · rerank 8.70 · dense #1, BM25 #1
2. Starter Kit p.10 · rerank 5.75 · BM25 only
3. GenAI MGF p.30–31 · rerank 5.69 · BM25 only

**LLM answer:** "…include accountability, data, trusted development and deployment, testing and assurance, and
content provenance, among others." (5 of 9; same in W8.) Accuracy 2.

**Was the gold chunk in candidates?** Yes: the only gold-page chunk (a contents-style list, `p1:c0`, pp.1–3) at
dense #4. The prose answer ("There are nine dimensions…", p.3, `p3:c5`) was at **dense #3**.
**In the top 3 after rerank?** No: in the hybrid_rerank run the top 3 are the three passages above; given the
dense top 10 plus every chunk that names the dimensions, the cross-encoder places `p3:c5` 9th of 18.

**LLM answer quality:** Incomplete (5 of 9).

**Root cause: reranker**, plus retrieval (chunk boundary) and a gold-label note.

**Why:** Dense retrieval had the answer in its top 3; after fusion and reranking it is gone, and the top 1 is the
Starter Kit's resource page, which names the framework but doesn't answer. The nine items also span chunk boundaries. p.3 carries the answer as well
as p.2.

**Proposed fix:** don't rerank by default (W9 decision); add p.3 to g006's gold pages; keep list sections together
at ingestion (as g004).

**Confidence:** High.

---

## Question 3 (id: g008)

**Question:** What specific function was the Veritas Initiative created to perform regarding the FEAT Principles?

**Gold source:** `Veritas Document 3A - FEAT Fairness Principles Assessment Methodology.pdf`, pp.4, 6, 7

**Top-3 retrieved (hybrid_rerank):**
1. MindForge Executive Handbook p.3 · rerank 5.52 · BM25 only
2. MindForge Operationalisation Handbook p.9 · rerank 5.52 · BM25 only
3. Starter Kit p.101 (references) · rerank 4.97 · dense #1

**LLM answer:** "The Veritas Initiative was created to operationalise the 14 FEAT Principles in the financial services
industry. It supports financial institutions by providing guidance, assessment methodologies, and toolkits…"
(accuracy 2; support "full": grounded in the MindForge passages, not the gold document).

**Was the gold chunk in candidates?** Yes: the answer-bearing chunk ("To help organisations apply the Principles,
Veritas Phase 1 … formulated the initial FEAT Fairness Principles Assessment Methodology", `p4:c7`) is dense #6.
**In the top 3 after rerank?** No (#9 of 84 when every Veritas chunk is reranked).

**LLM answer quality:** OK in substance, incomplete against the ideal (no phases, no 3A/3C documents).

**Root cause: retrieval (vocabulary gap)**, made worse by BM25.

**Why:** The question asks what Veritas was "created to perform"; the source says "to help organisations apply the
Principles". Other documents that *mention* Veritas by name outrank the document *about* it: BM25 adds them
(rank 1–2) and the cross-encoder rewards the name overlap.

**Proposed fix tried: HyDE (Stretch) — it made this question worse** (dense #6 → not in the top 10, both runs):
the hypothetical answer is generic ("operationalise FEAT across sectors"). Better candidate: a metadata route
(the question names "Veritas" → filter `source` to the Veritas documents), the W8 filter mechanism.

**Confidence:** High.

---

## Question 4 (id: g017)

**Question:** According to PDPA guidelines on AI Recommendation Systems, what three key elements should be
included in consumer notifications at the point of data collection?

**Gold source:** `Advisory Guidelines on the Use of Personal Data in AI Recommendation and Decision Systems.pdf`, pp.13–14

**Top-3 retrieved (hybrid_rerank):**
1. PDPA Key Concepts p.83 · rerank 3.68 · BM25 only
2. AI Recommendation guidelines p.10–11 · rerank 3.37
3. AI Recommendation guidelines p.13 (`c64`, consent/notification intro) · rerank 2.77 · dense #2

**LLM answer:** "…1) the purposes for which the personal data is being collected; 2) the intended use of the data;
and 3) any other relevant details…" (accuracy 1; W8 dense: accuracy 2, also three invented-ish items).

**Was the gold chunk in candidates?** A gold-*page* chunk yes (dense #1–2). The answer-bearing chunk (para. 9.5, "Organisations
are encouraged to provide information on the following…", `p13:c69`) **no**: dense #45, BM25 #25.
**In the top 3 after rerank?** No.

**LLM answer quality:** Wrong: it lists three items because the question asked for three.

**Root cause: question (false premise)**, with a retrieval failure underneath.

**Why:** The guideline lists **four** items, not three (the golden ideal answer says so). Asked for three, the model
produces three. Separately, para. 9.5 is phrased "the function of their product that requires…", far from
"consumer notifications at the point of data collection". The page-based hit metric counts this a success
(an intro chunk on p.13), which hides the retrieval failure.

**Proposed fix:** rephrase the golden question without the count ("what should notifications include…"); prompt:
"if the passages contradict a number in the question, say so". No retrieval technique fixes a false premise.

**Confidence:** High.

---

## Question 5 (id: g001)

**Question:** What are the four core principles set out by MAS in 2018 for responsible AIDA use in Singapore's
financial sector?

**Gold source:** `FEAT Principles Final.pdf`, pp.5–6

**Top-3 retrieved (hybrid_rerank):**
1. Starter Kit p.101 (references list naming "FEAT Principles") · rerank 6.39 · BM25 only
2. FEAT p.6 (`c18`, "Summary of Principles", Fairness sub-principles) · rerank 4.88 · dense #4
3. FEAT pp.4–5 (`c14`, "view the Principles in totality") · rerank 4.48 · dense #1

**LLM answer:** "1. Fairness … 2. Justifiability … 3. Accuracy … 4. Bias …" (accuracy **1**; with W8 dense the same
question scored **4**: "Fairness, Ethics, Accountability, Transparency").

**Was the gold chunk in candidates?** Yes (dense #1, #4). **In the top 3?** Yes (#2, #3).

**LLM answer quality:** Wrong: Justifiability, Accuracy and Bias are sub-headings *inside* the Fairness principle.

**Root cause: generation**, triggered by the reranked context.

**Why:** The top 3 had the right document, but the chunk that names all four principles (the title, `p1:c0`) was
dense #16 and the reranked context was the Fairness section; the model generalised from sub-principles. With W8's
dense top 3 it named the four correctly (the acronym "FEAT" appears in its passages).

**Proposed fix:** keep dense (W9 decision); prompt: "name only items the passages present as the answer's level
(principles, not sub-principles)" is too specific to ship — instead W11's generation-failure detector should catch
answers that contradict the passages.

**Confidence:** Medium (one run per configuration; the stream path in the UI declines this question instead).

---

## Pattern summary

| Root cause | Questions |
|---|---|
| Retrieval: chunk boundary (lists split across chunks) | g004, g006 (also partial in both) |
| Reranker / BM25 "mentions" chunks outranking the "about" chunk | g006, g008, g001 (top-1 is a BM25-only reference or intro chunk) |
| Retrieval: vocabulary gap | g008, g017 |
| Question: false premise | g017 |
| Generation | g001 (from the reranked context) |
| Gold label too narrow (answer also on another page) | g004 (p.13), g006 (p.3) |

The most common root cause is **retrieval of a whole list**: three of five answers are "partial" because a list is
split across chunks or the chunk that *mentions* the topic beats the one that *answers* it. The highest-leverage
fix for the capstone is **ingestion, not another retrieval stage**: keep a heading with its list (W10 re-ingestion),
correct two gold labels, and remove the count from g017. Adding HyDE was measured (Stretch) and did not help;
hybrid + rerank made three of these five worse.
