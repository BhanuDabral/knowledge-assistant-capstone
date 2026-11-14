"""src/ingest/parsers.py — PDF parsing with heading detection (W8, Topic 1).

The W8 notebooks parse PDF, HTML and DOCX. The capstone corpus is 15 PDFs, so this
module parses PDFs only, with PyMuPDF, and recovers the document's structure from
the layout: none of the 15 PDFs has bookmarks (measured in W8), so headings are
found from font size, as the W8 deck suggests for PDFs without heading styles.

A line is a heading when it is
  • set in a font clearly larger than the document's body text (the size with the most characters),
  • short (a title, not a paragraph) and contains words, not just a page number,
  • in a size class that is rare in the document (a size used on hundreds of lines is
    a text style, e.g. the Starter Kit's 14 pt call-outs, not a heading level), and
  • not repeated on several pages (running headers and footers),
  • starting with a capital letter or a digit (pull quotes continue a sentence), and
  • not on a contents page (dotted leaders, or more than 8 candidates on the page).
Heading levels are the rank of the heading's font size within the document (largest = 1).

The page text is rebuilt from the same lines, whitespace collapsed (like W6/W7's
pypdf reader), so every heading has a character offset in its page's text.
"""
from __future__ import annotations

import collections
import re
from dataclasses import dataclass
from pathlib import Path

HEADING_RATIO = 1.15          # heading font ≥ 1.15 × body font
MAX_HEADING_CHARS = 120       # longer lines are prose, not titles
MAX_LEVELS = 3                # deeper levels are folded into level 3
MAX_HEADINGS_PER_PAGE = 8     # more candidates on one page = a contents page or a diagram: none kept
MIN_SCANNED_CHARS = 50        # W8 Day 1 Cell 6: a "parsed" PDF with less text than this is likely scanned
_WORDS = re.compile(r"[A-Za-z]{2,}")
_LEADER = re.compile(r"\.{5,}|…{2,}")     # "Overview ........ 22": a contents entry


@dataclass
class Heading:
    page: int                 # 1-based
    offset: int               # character offset in that page's text
    level: int                # 1 = largest font in the document
    text: str


@dataclass
class ParsedPdf:
    pages: list[str]          # text of each page, whitespace collapsed
    headings: list[Heading]   # in reading order
    body_size: float


def _lines(doc) -> list[tuple[int, str, float]]:
    """(page index, text, font size) for every non-empty text line, in reading order."""
    out = []
    for pno, page in enumerate(doc):
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                text = " ".join("".join(s["text"] for s in line["spans"]).split())
                if text:
                    out.append((pno, text, round(max(s["size"] for s in line["spans"]), 1)))
    return out


def parse_pdf(path: str | Path) -> ParsedPdf:
    """Parse a PDF into page texts plus the headings detected from font sizes."""
    import pymupdf

    with pymupdf.open(str(path)) as doc:
        n_pages = len(doc)
        lines = _lines(doc)

    chars = collections.Counter()
    for _, text, size in lines:
        chars[size] += len(text)
    body = chars.most_common(1)[0][0] if chars else 0.0

    per_size = collections.Counter(size for _, _, size in lines)
    rare_limit = max(10, int(1.5 * n_pages))                 # a size class on more lines is a text style
    pages_with = collections.defaultdict(set)
    for pno, text, _ in lines:
        pages_with[text.lower()].add(pno)

    def candidate(text: str, size: float) -> bool:
        return (body > 0 and size >= body * HEADING_RATIO and len(text) <= MAX_HEADING_CHARS
                and (text[0].isupper() or text[0].isdigit()) and len(_WORDS.findall(text)) >= 1
                and per_size[size] <= rare_limit
                and len(pages_with[text.lower()]) < 3)            # running header / footer

    per_page = collections.Counter(pno for pno, text, size in lines if candidate(text, size))
    contents_pages = {pno for pno, text, _ in lines if _LEADER.search(text)}
    contents_pages |= {pno for pno, n in per_page.items() if n > MAX_HEADINGS_PER_PAGE}

    def is_heading_at(pno: int, text: str, size: float) -> bool:
        return pno not in contents_pages and candidate(text, size)

    sizes = sorted({size for pno, text, size in lines if is_heading_at(pno, text, size)}, reverse=True)
    level_of = {s: min(i + 1, MAX_LEVELS) for i, s in enumerate(sizes)}

    pages: list[list[str]] = [[] for _ in range(n_pages)]
    lengths = [0] * n_pages
    headings: list[Heading] = []
    prev = None                                               # (page, size, heading) of the last line, if a heading
    for pno, text, size in lines:
        offset = lengths[pno] + (1 if pages[pno] else 0)
        if is_heading_at(pno, text, size):
            if prev and prev[0] == pno and prev[1] == size:   # a title wrapped over two lines
                prev[2].text = f"{prev[2].text} {text}"
            else:
                h = Heading(pno + 1, offset, level_of[size], text)
                headings.append(h)
                prev = (pno, size, h)
        else:
            prev = None
        pages[pno].append(text)
        lengths[pno] = offset + len(text)
    return ParsedPdf([" ".join(p) for p in pages], headings, body)


def check_parsed(name: str, parsed: ParsedPdf) -> str | None:
    """The W8 scanned-PDF trap: a parse that 'succeeds' with (almost) no text. Returns a warning or None."""
    n = sum(len(p) for p in parsed.pages)
    if n < MIN_SCANNED_CHARS:
        return f"{name}: only {n} characters extracted, likely scanned (image-only) or broken: skipped"
    return None
