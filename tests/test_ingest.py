"""tests/test_ingest.py — the W8 ingestion pipeline: parse, chunk, scrub, enrich, filter. Offline.

Presidio and PyMuPDF are optional installs (requirements-ingest.txt): tests that need the real
libraries skip without them; the rest use a fake analyzer and synthetic parsed documents.
"""
import asyncio
from dataclasses import dataclass

import pytest

from src.ingest import chunkers as ch
from src.ingest import pii
from src.ingest import pipeline as pl
from src.ingest.parsers import Heading, ParsedPdf, check_parsed
from src.pipeline.settings import Settings
from src.rag import naive_rag as rag
from src.rag import qdrant_store as qs

pytestmark = [pytest.mark.filterwarnings("ignore:Local mode performs exact:UserWarning"),
              pytest.mark.filterwarnings("ignore:Payload indexes have no effect:UserWarning")]

BODY = "This sentence is body text about AI governance. " * 6


def doc() -> ParsedPdf:
    """Two pages; three headings (title L1, section L2, subsection L3)."""
    p1 = "Model Framework " + BODY + "1. Accountability " + BODY
    p2 = "1.1 Roles " + BODY
    return ParsedPdf([p1, p2], [Heading(1, 0, 1, "Model Framework"),
                                Heading(1, p1.index("1. Accountability"), 2, "1. Accountability"),
                                Heading(2, 0, 3, "1.1 Roles")], 11.0)


# ─── chunkers ────────────────────────────────────────────────────────────────

def test_sections_build_heading_trails():
    paths = [p for _, _, p in ch.sections(doc(), "Title")]
    assert paths == ["Model Framework", "Model Framework > 1. Accountability",
                     "Model Framework > 1. Accountability > 1.1 Roles"]


def test_heading_chunks_never_cross_a_heading_and_keep_pages():
    chunks = ch.chunk_parsed("x.pdf", doc(), "heading", "Title", size=200)
    for c in chunks:
        assert sum(h in c["text"] for h in ("1. Accountability", "1.1 Roles")) <= 1
        if c["text"].startswith("1.1 Roles"):
            assert c["page_start"] == 2 and c["section_path"].endswith("1.1 Roles")
    assert {c["page_start"] for c in chunks} == {1, 2}


def test_sentence_meta_matches_w7_chunk_text_and_adds_section():
    chunks = ch.chunk_parsed("x.pdf", doc(), "sentence-meta", "Title", size=200)
    w7 = [t.strip() for _, t in rag.chunk_sentences(ch.PageMap(doc().pages).text, 200)]
    assert [c["text"] for c in chunks] == w7
    assert all(c["section_path"].startswith("Model Framework") for c in chunks)


def test_small_sections_merge_forward():
    spans = [(0, 50, "a"), (50, 400, "b"), (400, 450, "c")]     # short first → joins b; short last → joins b
    assert ch._merge_small(spans) == [(0, 450, "b")]


def test_doc_without_headings_uses_title():
    parsed = ParsedPdf(["Plain text. " * 30], [], 11.0)
    assert {c["section_path"] for c in ch.chunk_parsed("n.pdf", parsed, "heading", "MAS Notice")} == {"MAS Notice"}


def test_unknown_chunker_rejected():
    with pytest.raises(ValueError):
        ch.chunk_parsed("x.pdf", doc(), "semantic", "T")


def test_scanned_pdf_trap_is_reported():
    assert check_parsed("scan.pdf", ParsedPdf(["", " "], [], 0.0))
    assert check_parsed("ok.pdf", doc()) is None


def test_parse_pdf_finds_large_font_heading(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    from src.ingest.parsers import parse_pdf
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "Data Protection Overview", fontsize=20)
    for i in range(12):
        page.insert_text((72, 110 + 14 * i), f"Body line {i} explains the obligation in plain words.", fontsize=11)
    path = tmp_path / "t.pdf"
    pdf.save(str(path))
    parsed = parse_pdf(path)
    assert [h.text for h in parsed.headings] == ["Data Protection Overview"]
    assert parsed.body_size == 11.0 and parsed.pages[0].startswith("Data Protection Overview")


# ─── PII ─────────────────────────────────────────────────────────────────────

def test_regex_leg_catches_formats_but_not_years_or_clauses():
    r = pii.scrub_regex("Email dpo@abc.org or call +65 6377 3131; NRIC S1234567D. "
                        "Issued 2019 2020, see clause 3.1.2 and page 157.")
    assert {f["type"] for f in r.flags} == {"EMAIL", "PHONE", "NRIC"}
    assert "[EMAIL]" in r.text and "[PHONE]" in r.text and "[NRIC]" in r.text
    assert "2019 2020" in r.text and "3.1.2" in r.text and "157" in r.text


@pytest.mark.parametrize("span,expected", [
    ("Gen AI", True), ("Julius Baer’s", True), ("data96", True), ("› Bias", True), ("Y.", True),
    ("Sarah", False), ("John Tan’s", False), ("Marco Tulio Ribeiro", False)])
def test_not_a_person_rules(span, expected):
    assert pii.not_a_person(span) is expected


@dataclass
class R:                                    # the fields of a Presidio RecognizerResult we use
    entity_type: str
    start: int
    end: int
    score: float


class FakeAnalyzer:
    """Tags every occurrence of the given words as PERSON (score 0.85), like spaCy-sm does."""

    def __init__(self, *names):
        self.names = names

    def analyze(self, text, language, entities, score_threshold):
        return [R("PERSON", i, i + len(n), 0.85) for n in self.names
                for i in [j for j in range(len(text)) if text.startswith(n, j)]]


def test_hybrid_flags_report_the_analysed_text():
    """The notebook/guide bug: flags indexed the ORIGINAL text with offsets from the regex-scrubbed text."""
    text = "Contact sarah.chen@acme.com today. You can also reach Michael Torres."
    r = pii.scrub_pii(text, analyzer=FakeAnalyzer("Michael Torres", "Gen AI"))
    assert r.text == "Contact [EMAIL] today. You can also reach [PERSON]."
    assert [f["matched"] for f in r.flags] == ["sarah.chen@acme.com", "Michael Torres"]


def test_allow_words_are_not_redacted():
    r = pii.scrub_pii("Gen AI risks for Sarah.", analyzer=FakeAnalyzer("Gen AI", "Sarah"))
    assert r.text == "Gen AI risks for [PERSON]." and r.types == ["PERSON"]


def test_real_presidio_on_small_model():
    pytest.importorskip("presidio_analyzer")
    pytest.importorskip("en_core_web_sm")
    r = pii.scrub_pii("Please ask Michael Torres in Singapore about MAS rules.")
    assert "Michael Torres" not in r.text
    assert "Singapore" in r.text and "MAS" in r.text           # narrow policy: no LOCATION / ORG


# ─── pipeline + filters ──────────────────────────────────────────────────────

@pytest.fixture
def corpus(tmp_path, monkeypatch):
    (tmp_path / "feat.md").write_text("FEAT means fairness and ethics. Ask Sarah at dpo@abc.org. " * 8)
    (tmp_path / "pdpa.txt").write_text("The PDPA research exception has four conditions. " * 8)
    (tmp_path / "empty.txt").write_text("  ")
    monkeypatch.setattr(pl, "get_analyzer", lambda: FakeAnalyzer("Sarah"))
    meta = {"feat.md": {"title": "FEAT", "publisher": "MAS", "date": "2018", "year": 2018, "version": "2018"},
            "pdpa.txt": {"title": "PDPA", "publisher": "PDPC", "date": "2026-04-29", "year": 2026, "version": "r"}}
    monkeypatch.setattr(pl, "load_doc_meta", lambda path=None: meta)
    return tmp_path


def test_chunk_corpus_scrubs_enriches_and_skips_empty(corpus):
    chunks, report = pl.chunk_corpus(corpus, "heading")
    assert "empty.txt" in report.summary()["skipped"]
    schema = {"chunk_id", "source", "doc_type", "section_path", "page", "date", "language", "version",
              "ingested_at"}
    assert all(schema <= c.keys() for c in chunks)
    feat = [c for c in chunks if c["source"] == "feat.md"]
    assert all("Sarah" not in c["text"] and "dpo@abc.org" not in c["text"] for c in feat)
    assert all(c["has_pii"] and c["pii_types"] == ["EMAIL", "PERSON"] for c in feat)
    assert {c["publisher"] for c in chunks} == {"MAS", "PDPC"} and feat[0]["year"] == 2018


def test_ingest_corpus_returns_rag_index_and_filters_work(corpus):
    index, report = asyncio.run(pl.ingest_corpus(corpus, Settings(use_fake=True), "sentence-meta"))
    assert index.meta["scrubber"].startswith("regex+presidio") and index.meta["pii"]["pii_flags"] > 0
    v = rag.fake_embed(["FEAT fairness ethics"])[0]
    assert {h["publisher"] for h in index.search(v, 5, filters={"publisher": "PDPC"})} == {"PDPC"}
    assert {h["year"] for h in index.search(v, 5, filters={"year": {"gte": 2020}})} == {2026}
    client = qs.get_client(":memory:")
    q = qs.upsert_index(index, "v2", client)
    assert q.meta["scrubber"] == index.meta["scrubber"]
    hits = q.search(v, 3, filters={"publisher": "MAS"})
    assert hits and all(h["publisher"] == "MAS" and "section_path" in h for h in hits)
    assert [h["chunk_id"] for h in q.search(v, 3)] == [h["chunk_id"] for h in index.search(v, 3)]


def test_build_filter_and_matches_agree():
    f = qs.build_filter({"publisher": "MAS", "year": {"gte": 2024}})
    assert len(f.must) == 3                     # W10: + the live (not tombstoned) condition, first
    assert qs.build_filter({"publisher": "MAS"}, include_deleted=True).must[0].key == "publisher"
    assert qs.matches({"publisher": "MAS", "year": 2026}, {"publisher": "MAS", "year": {"gte": 2024}})
    assert not qs.matches({"publisher": "MAS", "year": 2018}, {"year": {"gte": 2024}})
    assert not qs.matches({"publisher": "MAS"}, {"year": {"gte": 2024}})
    assert qs.build_filter(None, include_deleted=True) is None
    assert len(qs.build_filter(None).must) == 1  # W10: even with no filters, live chunks only
