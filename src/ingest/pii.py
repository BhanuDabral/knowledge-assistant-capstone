"""src/ingest/pii.py — PII scrubbing at ingestion: regex + Presidio + audit (W8, Topic 4).

The W8 "three legs": regex for fixed formats, Presidio NER for names, and a human audit
(docs/wk8-pii-audit.md). Text is scrubbed BEFORE it is embedded, so PII never reaches
the vector store (W8 Day 2 Cell 4: anything in the store is one query away).

Capstone policy (W8 decision: narrow scrub, ADR 0001 §14):
  • Only PERSONAL entities are redacted. The corpus is public regulator text; Presidio's
    default entity list would also redact LOCATION / ORGANIZATION / DATE_TIME, i.e.
    "Singapore" (298×), "MAS" (103×), "PDPC" and "20 days" (measured in W8 Track A, where
    the default turned "20 days of paid annual leave" into "<DATE_TIME> of paid <DATE_TIME> leave").
  • Presidio runs on en_core_web_sm explicitly. Its default engine silently downloads
    en_core_web_lg (400 MB), which W8 Track A hit.
  • not_a_person() / ALLOW_WORDS encode what the audit found to be false PERSON hits.
  • Flags record what was found in the text Presidio actually analysed. (The notebook's and
    the Growth Guide's hybrid scrubbers index the original text with offsets from the
    regex-scrubbed text, so their audit log shows the wrong words: "u can also rea".)

Replacements are typed placeholders, e.g. [EMAIL], [PERSON], so a chunk stays readable.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Leg 1: regex, for fixed formats. Strict on purpose: this corpus is full of years, clause
# numbers and page numbers that a loose phone pattern would eat ("2019 2020", "3.1.2").
REGEX_PATTERNS: dict[str, re.Pattern] = {
    "EMAIL": re.compile(r"\b[\w.%+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}\b"),
    "PHONE": re.compile(
        r"(?<![\w+])(?:\+\d{1,3}[\s-]?(?:\(\d{1,4}\)[\s-]?)?\d{2,4}[\s-]?\d{3,4}(?:[\s-]?\d{3,4})?"   # +65 6123 4567
        r"|\(\d{3}\)\s?\d{3}-\d{4}"                                                                    # (555) 555-1234
        r"|\b[689]\d{3}[\s-]\d{4})\b"),                                                                # SG 6123 4567
    "NRIC": re.compile(r"\b[STFGM]\d{7}[A-Z]\b"),                                                      # Singapore NRIC / FIN
}

# W8 activity (PII stress test, docs/adr/pii_stress_test_findings.md): generic fixes for formats
# people use to dodge scrapers. Checked to fire 0 times on the capstone corpus, so they add recall
# without touching its text. Organisation-specific ID formats and full addresses are NOT here:
# they are proposals in the findings (they must be tuned per organisation / need the audit).
_DIGIT_WORD = r"(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)"
EXTENDED_PATTERNS: dict[str, re.Pattern] = {
    "EMAIL": re.compile(                                            # alice [at] example [dot] com · ＠ ．
        r"\b[\w.-]+\s*(?:[\[(]\s*at\s*[\])]|＠)\s*[\w-]+(?:\s*(?:[\[(]\s*dot\s*[\])]|．|\.)\s*[\w-]+)+", re.I),
    "PHONE": re.compile(
        rf"\b{_DIGIT_WORD}(?:\s+{_DIGIT_WORD}){{6,}}\b"            # seven+ spelled-out digits
        r"|(?<![\w.])\d(?:\s+(?:\.\s+)?\d){8,}(?![\w.])", re.I),  # 4 0 4 . 5 5 5 . 0 1 8 2: a space between
                                                                   # EVERY digit (a looser first try hit 62
                                                                   # arXiv ids / DOIs / page lists in the corpus)
    "CARD": re.compile(r"\*{2,}[-\s]*\*{2,}[-\s]*\*{2,}[-\s]*\d{4}\b"),  # masked card ****-****-****-4521
}

# Leg 2: Presidio, personal entities only.
PRESIDIO_ENTITIES = ["PERSON", "EMAIL_ADDRESS", "PHONE_NUMBER", "IBAN_CODE", "CREDIT_CARD"]
SCORE_THRESHOLD = 0.6
SPACY_MODEL = "en_core_web_sm"
# Leg 3 feedback (the W8 audit, docs/wk8-pii-audit.md). Before these two rules, Presidio's small
# model tagged 1,704 PERSON spans in 989 of 5,230 chunks (19%), mostly corpus vocabulary:
# "Gen AI" ×159, "Handbook" ×117, "Starter Kit" ×39, "Refer", "Bias", "RAG", "Julius Baer" (a bank),
# "Jensen Shannon" (a divergence measure); the 10-chunk audit added glossary headwords ("Deep Learning",
# "Cloud Computing", "Skill"). A span is NOT treated as a person when
#   (1) it doesn't start with a capital letter or contains a digit ("data96", "› Bias", "al", URLs), or
#   (2) every word in it is corpus vocabulary from this list (words seen as false positives).
# Anything that looks like a name is still redacted, including the guidelines' fictional example
# people ("John Tan") and bibliography authors: the scrubber cannot tell public or invented names
# from private ones, so it errs on the side of redaction.
ALLOW_WORDS = frozenset("""
a abc addendum agentic ai alibaba annex apec app appendix approach assessment backups baer benchmark
bias biased cap cbpr checklist chi-square cloud company condominium continuous cv cyber data dayos depth
disallow draft drift exception family feat fis for gen generative guidance guides handbook input interests
interview jensen joint julius justifications kit litmus llm based mastercard accuracy mind model moonshot of output
organisation paragraphs practices prepare principle principles project rag ragas recruiter refer replica
resaro response ror sandbox screens shannon sierra socio specific starter store subject testing the tiered
toxigen uplift varying vulcan wallet xyz
learning deep machine supervised unsupervised computing skill recourse creations
""".split())
_POSSESSIVE = re.compile(r"[’']s$")


def not_a_person(span: str) -> bool:
    """The audit's two rules for discarding a Presidio PERSON span (see ALLOW_WORDS)."""
    span = span.strip()
    if not span or not span[0].isupper() or any(ch.isdigit() for ch in span):
        return True
    words = [_POSSESSIVE.sub("", w).strip(".,:;()").lower() for w in re.split(r"[\s\-]+", span)]
    return all(w in ALLOW_WORDS or len(w) == 1 for w in words if w)       # a lone initial ("Y.") names no one

_analyzer = None


def get_analyzer():
    """Presidio AnalyzerEngine on en_core_web_sm, built once (~2 s)."""
    global _analyzer
    if _analyzer is None:
        from presidio_analyzer import AnalyzerEngine
        from presidio_analyzer.nlp_engine import NlpEngineProvider
        nlp = NlpEngineProvider(nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": SPACY_MODEL}]}).create_engine()
        _analyzer = AnalyzerEngine(nlp_engine=nlp, supported_languages=["en"])
    return _analyzer


@dataclass
class ScrubResult:
    text: str
    flags: list[dict] = field(default_factory=list)      # {leg, type, matched, score}

    @property
    def types(self) -> list[str]:
        return sorted({f["type"] for f in self.flags})


def _replace_spans(text: str, spans: list[tuple[int, int, str]]) -> str:
    """Replace (start, end, label) spans right-to-left so earlier offsets stay valid."""
    for start, end, label in sorted(spans, reverse=True):
        text = text[:start] + f"[{label}]" + text[end:]
    return text


def scrub_regex(text: str, extended: bool = True) -> ScrubResult:
    """Leg 1. extended=False is the pre-activity baseline (used by scripts/pii_stress_test.py)."""
    spans, flags = [], []
    patterns = list(REGEX_PATTERNS.items()) + (list(EXTENDED_PATTERNS.items()) if extended else [])
    for label, pattern in patterns:
        for m in pattern.finditer(text):
            if any(s < m.end() and m.start() < e for s, e, _ in spans):     # overlaps an earlier match
                continue
            spans.append((m.start(), m.end(), label))
            flags.append({"leg": "regex", "type": label, "matched": m.group(), "score": 1.0})
    return ScrubResult(_replace_spans(text, spans), flags)


def _not_all_propn(analyzer, text: str, start: int, end: int) -> bool:
    """W16: True when a PERSON span contains a word spaCy does not tag as a proper noun ('Convert' → VERB)."""
    doc = analyzer.nlp_engine.nlp["en"](text)
    span = doc.char_span(start, end, alignment_mode="expand")
    return span is None or any(t.pos_ != "PROPN" for t in span if not t.is_punct)


def scrub_presidio(text: str, analyzer=None, entities: list[str] | None = None,
                   require_propn: bool = False) -> ScrubResult:
    """entities (W16): a narrower list for a caller that needs one. require_propn (W16, the agent's question
    guard): keep a PERSON span only if every word in it is a proper noun — measured to remove the one false
    positive in 131 set questions ('Convert' in "Convert 90 minutes to hours.") and keep real names."""
    analyzer = analyzer or get_analyzer()
    results = analyzer.analyze(text=text, language="en", entities=entities or PRESIDIO_ENTITIES,
                               score_threshold=SCORE_THRESHOLD)
    spans, flags = [], []
    for r in sorted(results, key=lambda r: (r.start, -r.end)):
        matched = text[r.start:r.end]                       # offsets belong to THIS text
        if "[" in matched or (r.entity_type == "PERSON" and not_a_person(matched)):   # placeholder / audit rule
            continue
        if require_propn and r.entity_type == "PERSON" and _not_all_propn(analyzer, text, r.start, r.end):
            continue
        if any(s < r.end and r.start < e for s, e, _ in spans):
            continue
        label = {"EMAIL_ADDRESS": "EMAIL", "PHONE_NUMBER": "PHONE"}.get(r.entity_type, r.entity_type)
        spans.append((r.start, r.end, label))
        flags.append({"leg": "presidio", "type": label, "matched": matched, "score": round(r.score, 2)})
    return ScrubResult(_replace_spans(text, spans), flags)


def scrub_pii(text: str, use_presidio: bool = True, analyzer=None, extended: bool = True,
              entities: list[str] | None = None, require_propn: bool = False) -> ScrubResult:
    """Leg 1 (regex) then leg 2 (Presidio) on the regex-scrubbed text. Leg 3 is the human audit."""
    first = scrub_regex(text, extended)
    if not use_presidio:
        return first
    second = scrub_presidio(first.text, analyzer, entities, require_propn)
    return ScrubResult(second.text, first.flags + second.flags)
