"""src/ingest/chunkers.py — two W8 chunkers that know the document's sections (Topic 2).

Both start from a ParsedPdf (page texts + detected headings) and return chunks that keep
the PDF pages they span (page_start/page_end, as in W6/W7, so the page-hit KPI still works)
plus a section_path such as 'Guidelines on AI Risk Management > 3. AI Oversight > AI Inventory'.

  "sentence-meta"  W7's sentence-aware chunks (≤ 500 characters, whole sentences), unchanged;
                   each chunk is labelled with the section it starts in. Metadata only.
  "heading"        structure-aware: the text is first cut at every heading, then each section
                   is packed into sentence-aware chunks. A chunk never crosses a heading.
                   Sections shorter than MIN_SECTION_CHARS (a heading with a line under it)
                   are merged into the next section, so they don't become tiny chunks.

The W8 deck's rule is "use the document's own structure when it has one". The capstone's PDFs
have no bookmarks, so the structure is the font-size headings found in parsers.py. Which of the
two is better is measured (scripts/run_rag_eval.py), not assumed.
"""
from __future__ import annotations

from bisect import bisect_right

from src.ingest.parsers import Heading, ParsedPdf
from src.rag.naive_rag import chunk_sentences, doc_slug

INGEST_CHUNKERS = ("sentence-meta", "heading")
MIN_SECTION_CHARS = 200


class PageMap:
    """Join page texts with single spaces and map any character offset back to its 1-based page."""

    def __init__(self, pages: list[str]):
        self.starts, pos = [], 0
        for text in pages:
            self.starts.append(pos)
            pos += len(text) + 1
        self.text = " ".join(pages)

    def page_at(self, offset: int) -> int:
        return max(1, bisect_right(self.starts, offset))

    def offset_of(self, h: Heading) -> int:
        return self.starts[h.page - 1] + h.offset


def _path_at(stack: list[tuple[int, str]]) -> str:
    return " > ".join(text for _, text in stack)


def _push(stack: list[tuple[int, str]], h: Heading) -> None:
    """Keep the heading trail: a new heading replaces everything at its level or deeper."""
    while stack and stack[-1][0] >= h.level:
        stack.pop()
    stack.append((h.level, h.text))


def sections(parsed: ParsedPdf, title: str) -> list[tuple[int, int, str]]:
    """(start, end, section_path) spans of the joined text, one per heading (plus any preamble)."""
    pm = PageMap(parsed.pages)
    cuts = [(pm.offset_of(h), h) for h in parsed.headings]
    out: list[tuple[int, int, str]] = []
    stack: list[tuple[int, str]] = []
    if not cuts or cuts[0][0] > 0:
        out.append((0, cuts[0][0] if cuts else len(pm.text), title))
    for i, (start, h) in enumerate(cuts):
        _push(stack, h)
        end = cuts[i + 1][0] if i + 1 < len(cuts) else len(pm.text)
        out.append((start, end, _path_at(stack) or title))
    return [s for s in out if pm.text[s[0]:s[1]].strip()]


def _merge_small(spans: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    """Fold sections shorter than MIN_SECTION_CHARS into the next one (which keeps its own path)."""
    merged: list[tuple[int, int, str]] = []
    carry = None
    for start, end, path in spans:
        if carry is not None:
            start = carry
        if end - start < MIN_SECTION_CHARS:
            carry = start
            continue
        carry = None
        merged.append((start, end, path))
    if carry is not None:                                    # a short last section joins the previous one
        if merged:
            s, _, p = merged.pop()
            merged.append((s, spans[-1][1], p))
        else:
            merged.append((carry, spans[-1][1], spans[-1][2]))
    return merged


def chunk_parsed(filename: str, parsed: ParsedPdf, chunker: str, title: str, size: int = 500) -> list[dict]:
    """Chunk one parsed PDF. Every chunk: chunk_id, source, page_start, page_end, section_path, text."""
    if chunker not in INGEST_CHUNKERS:
        raise ValueError(f"chunker must be one of {INGEST_CHUNKERS}, got {chunker!r}")
    pm = PageMap(parsed.pages)
    secs = sections(parsed, title)
    if chunker == "heading":
        spans = []
        for s_start, s_end, path in _merge_small(secs):
            spans += [(s_start + off, text, path) for off, text in chunk_sentences(pm.text[s_start:s_end], size)]
    else:                                                    # sentence-meta: W7 chunks, labelled
        starts = [s for s, _, _ in secs]
        spans = []
        for off, text in chunk_sentences(pm.text, size):
            i = bisect_right(starts, off) - 1
            spans.append((off, text, secs[i][2] if i >= 0 else title))
    slug, chunks = doc_slug(filename), []
    for idx, (start, text, path) in enumerate(spans):
        text = text.strip()
        if not text:
            continue
        first, last = pm.page_at(start), pm.page_at(start + len(text) - 1)
        chunks.append({"chunk_id": f"{slug}:p{first}:c{idx}", "source": filename,
                       "page_start": first, "page_end": last, "section_path": path, "text": text})
    return chunks
