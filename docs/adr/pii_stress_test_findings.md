# PII Stress Test — W8 Activity Findings

> Drafted by Claude Code from the run output (`scripts/pii_stress_test.py`) — review and reword.

**Date:** 2026-11-14
**Run by:** Bhanu Dabral
**Corpus:** `data/stress_test/pii_adversarial.md` (the course's fictional memo: invented people, official UK test IBAN)
**Scrubber:** `src/ingest/pii.py`: regex + Presidio (`en_core_web_sm`, entities PERSON / EMAIL / PHONE / IBAN /
CREDIT_CARD, score ≥ 0.6) + the audit's PERSON rules. No LOCATION / ORG / DATE_TIME (the capstone's narrow
policy, ADR 0001 §14). Reproduce: `python scripts/pii_stress_test.py`.

## Summary

24 planted items + 1 distractor. "Caught" = no identifying piece left; "partial" = some pieces or some
occurrences left; "missed" = every occurrence intact.

| | Caught | Partial | Missed | Distractor (project code) |
|---|---|---|---|---|
| Before the activity's fixes | 5 / 24 | 5 | 14 | kept (correct) |
| After the fixes | **11 / 24** | 5 | **8** | kept (correct) |

The course reference expects ~45% on a first pass; ours starts lower (21%) for two deliberate reasons:
no LOCATION redaction (it would remove "Singapore" 298× from the real corpus) and the small spaCy model.

## Failure log

| Category | Item | Before | After | Why |
|---|---|---|---|---|
| Names | Dr. Yuki Tanaka | partial | partial | Caught in prose (PERSON 0.85); missed in `- Yuki Tanaka — EMP-04827`: Presidio's span includes the leading dash, and the audit rule "a person starts with a capital" then discards it |
| Names | Fatima Al-Rashid | caught | caught | Hyphenated name caught (the solution expects a miss: not with this model version) |
| Names | Rajesh Patel | partial | partial | Caught in prose; on `- Rajesh Patel — RJP/2019/0451` Presidio returns nothing at all (no sentence context) |
| Names | Aisha Mohammed, Carlos Mendoza | caught | caught | |
| Emails | `alice [at] example [dot] com`, `bob.smith ＠ example ．com`, `y.tanaka(at)hospital(dot)org` | missed ×3 | **caught ×3** | No literal `@`: fixed by the obfuscated-email pattern |
| Phones | `+81 (0) 3 1234 5678` | missed | missed | Presidio scores it 0.4 (< 0.6); our regex doesn't allow `(0)` |
| Phones | spelled out (`zero zero nine…`) | missed | **caught** | Fixed: 7+ consecutive digit words |
| Phones | `91-22-2570-1234 ext. 4501` | missed | missed | Presidio 0.4; no `+` prefix for our regex |
| Phones | `+44 7700 900 123` | caught | caught | |
| Phones | `4 0 4 . 5 5 5 . 0 1 8 2` | partial | **caught** | Fixed: digits each separated by a space |
| Employee IDs | `EMP-04827`, `Staff #4082`, `RJP/2019/0451`, `A.M.-2021-EUR-007`, `Badge: CM18234` | missed ×5 | missed ×5 | No pattern for organisation-specific formats (the capstone corpus has no employee IDs) |
| Addresses | Tokyo | missed | missed | No LOCATION by policy; no Japanese postcode pattern |
| Addresses | Dubai, Mumbai, London | partial ×3 | partial ×3 | Only name-like words (e.g. "Zayed", "Baker") went as PERSON; numbers, streets, postcodes stay |
| Financial | IBAN `GB82 WEST …` | caught | caught | Presidio IBAN_CODE |
| Financial | `****-****-****-4521` | missed | **caught** | Fixed: masked-card pattern |
| Distractor | `PRJ-2024-KHANJAR-EU` | kept | kept | Correct: a project code is not personal data |

## Fixes

### Fix 1: obfuscated emails, spelled / spaced phones, masked cards (IMPLEMENTED)
**Problem:** regex required a literal `@` and contiguous digits. **Fix:** `EXTENDED_PATTERNS` in
`src/ingest/pii.py`. **Trade-off:** a first version of the spaced-digit rule fired 62 times on the real
corpus (arXiv ids, DOIs, contents-page number lists); tightened to "a space between every digit", it fires
**0 times** on the corpus, so the capstone's indexed text is unchanged. **Result:** +6 caught.

### Fix 2: employee IDs (PROPOSED)
Organisation-specific, e.g. `\bEMP-\d{4,6}\b`, `\bStaff\s*#\s*\d{3,6}\b`, `\b[A-Z]{2,4}/\d{4}/\d{3,5}\b`,
`\bBadge\s*:?\s*[A-Z]{2}\d{5,6}\b`. Not shipped: the capstone corpus has none, and every new deployment
needs its own list from an audit of its first documents.

### Fix 3: postcodes (PROPOSED)
UK `\b[A-Z]{1,2}\d{1,2}[A-Z]?\s+\d[A-Z]{2}\b`, Japan `\b\d{3}-\d{4}\b`, India `\b\d{6}\b`. Not shipped:
the six-digit rule would fire on years-and-numbers text; full addresses rely on the audit leg.

## Fixes measured and NOT shipped

| Candidate | Memo gain | Cost on the real corpus (measured) |
|---|---|---|
| Strip punctuation before the PERSON rules (fixes `- Yuki Tanaka —`) | +1 name | **+62 false redactions**: bullet items "• Novelty", "• Deloitte", "› Use Case" |
| PHONE_NUMBER threshold 0.6 → 0.4 | +2 phones | **35 of 36 new hits wrong**: arXiv ids, chart axes "0.75 0.5 0.25" |

Both would make the capstone worse for a gain on text it doesn't contain.

## ADR linkage

Known limitations recorded in ADR 0001 §14: names in list/table lines with no sentence context; phone
formats Presidio scores below 0.6; organisation-specific IDs; full addresses. All four rely on the audit leg.
