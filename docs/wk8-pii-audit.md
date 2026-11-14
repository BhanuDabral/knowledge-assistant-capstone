# W8 PII Audit — capstone_chunks_v2

> Drafted by Claude Code from the ingestion run and the audit below — review and reword.

**Date:** 2026-11-14
**Corpus:** `data/corpus/raw/` (15 public PDFs from IMDA, PDPC, the AI Verify Foundation and MAS; `SAFR.pdf` v1.0 excluded)
**Pipeline:** `python scripts/ingest_corpus.py --chunker sentence-meta --collection capstone_chunks_v2`
**Scrubber:** `src/ingest/pii.py`: regex (EMAIL, PHONE, NRIC + the activity's extended patterns) → Presidio on
`en_core_web_sm` (PERSON, EMAIL_ADDRESS, PHONE_NUMBER, IBAN_CODE, CREDIT_CARD; score ≥ 0.6) → the audit rules below
**Total chunks ingested:** 5,230
**PII flags raised:** 761 in 371 chunks (**7.1%** of chunks): PERSON 757, EMAIL 3, PHONE 1

The matched values stay on this machine (`data/index/v2-sentence-meta.pii.json`, git-ignored). This file
reports counts and types only.

## What kind of PII this corpus holds

A census before any tuning: the corpus is public regulator text, and almost none of it is personal data.

| Found | Count | What it is | Action |
|---|---|---|---|
| Emails | 3 | Illustrative addresses in examples (`…@abc.org`, `…@bank.com`) | Redacted |
| Phone numbers | 1 | A regulator's published office number | Redacted |
| NRIC / FIN | 0 | | — |
| Person names | 757 | Fictional people in the PDPA guidelines' worked examples (e.g. "Sarah", "John Tan"), bibliography authors in Veritas 3C and the Starter Kit, initials | Redacted (see *Decisions*) |

Where the flags fall: PDPA Key Concepts 213 (its worked examples), Veritas 3C 190 and the Starter Kit 180
(reference lists), MindForge Operationalisation Handbook 56, Veritas 3A 38, all others ≤ 29.

## Leg 2 tuning: what the audit changed

| Step | PERSON flags | Chunks flagged | Change |
|---|---|---|---|
| Presidio, personal entities only (no LOCATION / ORG / DATE_TIME) | 1,704 | 989 (19%) | — |
| + rules 1 and 2, measured together over two audit passes: (1) a name starts with a capital and has no digits; (2) skip spans made only of corpus words that aren't names, or lone initials | 765 | 379 | drops "data96", "› Bias", "al", URLs, "Gen AI" ×159, "Handbook" ×117, "Starter Kit" ×39, "Refer", "Bias", "RAG", a bank's name, "Jensen Shannon" |
| + glossary headwords from the 10-chunk audit | **757** | **371 (7.1%)** | "Deep Learning", "Cloud Computing", "Skill" … |

Why not Presidio's defaults: on this corpus they would redact "Singapore" (298×), "MAS" (103×), "PDPC" (40×) and
durations like "20 days": the substance of the answers (W8 Track A showed the same damage on the course's sample).

## Sample audit — 10 random chunks

Fetched reproducibly from the final index (`random.seed(8)`, `random.sample(chunks, 10)`), read in full.

| Chunk ID | Text preview | PII in text? | Notes |
|---|---|---|---|
| mgf-for-agentic-ai…:p37:c230 | "Stability Solutions is a company based in the US and Singapore…" | none | Company case study; correctly untouched |
| mindforge…operationalisation…:p134:c931 | "Deep Learning: A machine learning technique…" | none | First pass redacted "Deep Learning" as PERSON → glossary rule added; now kept |
| mindforge…operationalisation…:p140:c972 | "AI's capability to behave with a degree of autonomy…" | none | Risk taxonomy table |
| advisory-guidelines…ai-recommendation…:p4:c16 | "They neither modify nor supplement in any way the legal effect…" | none | Legal-effect clause |
| guidelines-on-ai-risk-management:p26:c154 | "AI use cases assessed as having high risk materiality…" | none | |
| advisory-guidelines…key-concepts…:p62:c358 | "Organisations should also consider whether there could be any negative impact…" | none | |
| advisory-guidelines…key-concepts…:p113:c697 | "Where the derived data involves grouping or labelling individuals…" | none | |
| advisory-guidelines…ai-recommendation…:p18:c103 | "Additional resources 10.9 Organisations may wish to refer…" | none | |
| mindforge…executive…:p12:c59 | "A mapping of this Handbook's Considerations…" | none | |
| veritas-document-3c…:p19:c112 | "Feature term grade instalment initial_list_status dti…" | none | A loan-model feature table; no person |

**Result:** 0 unredacted personal data in 10 chunks; 1 false positive found and fixed (glossary headword).

**Residual scan:** every regex pattern (base + extended) run over all 5,230 scrubbed chunks: **0** emails, phones,
NRICs or masked cards left.

## Gaps identified

- [x] Glossary headwords tagged as PERSON by the small model: fixed (rule 2 words).
- [ ] Names in list or table lines with no sentence around them can be missed (stress test: "- Rajesh Patel — RJP/…").
- [ ] **Inconsistent coverage of one name** (found while preparing the UI evidence, outside the random sample):
      PDPA p.17 (`…key-concepts…:p17:c82`) redacts a fictional example person in one sentence but keeps the
      same first name in the next ("…personal data of B…"). The small model scores each mention separately.
      Possible fix: once a span is redacted in a chunk, redact every other exact occurrence in that chunk.
- [ ] **Example street addresses stay** (`…key-concepts…:p20:c105`, an invented "Block … Avenue …" address used
      to explain what personal data is). Expected under the narrow policy (no LOCATION); the text is a public
      teaching example, so it is accepted here, but a confidential corpus would need an address rule.
- [ ] Phone formats Presidio scores below 0.6 (`+81 (0) 3 …`, `91-22-…`). Lowering the threshold was measured:
      35 of 36 new corpus hits were wrong (arXiv ids, chart axes), so not shipped.
- [ ] Organisation-specific ID formats: none in this corpus; would need patterns per deployment.
- [ ] Bibliography authors and the guidelines' fictional people are redacted although they are public or
      invented: accepted over-redaction (the scrubber can't tell them from private names; no golden question needs them).

## Action items

- [ ] Re-run this audit (10 random + residual scan) on every re-ingestion; the script prints the counts.
- [ ] If confidential documents are ever added, revisit: the large spaCy model, LOCATION for addresses, and
      organisation-specific ID patterns (`docs/adr/pii_stress_test_findings.md`, fixes 2–3).
