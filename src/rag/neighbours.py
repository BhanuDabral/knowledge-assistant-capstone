"""src/rag/neighbours.py — give each retrieved passage its neighbours back (task success plan, step 2).

The cause it fixes: the chunker cuts at about 500 characters, so a list is often split from its lead-in. Dense search then
finds the lead-in ("It is good practice to adopt the following practices:") and the items sit in the next chunk, which
the model never sees. Labelling the 18 answerable golden questions showed this directly (scripts/label_coverage.py).

What it does: after the search, each hit is widened with up to `before` chunks before it and `after` chunks after it, from
the same document, joined in reading order. The hit keeps its chunk id, score and rank, so citations, the API and the
UI are unchanged; only its text and page span grow, and `neighbours` lists the chunk ids that were added.

  • A hit never absorbs another hit, and a neighbour is given to one hit only (best rank first), so nothing is sent twice.
  • The repeated characters between two pieces of one long sentence are dropped when they are joined.
  • Live chunks only: source_chunks() leaves tombstoned chunks out (W10).
  • If the lookup fails, the plain hits are returned and a warning is logged: a worse answer beats no answer.

Switch: PIPELINE_RAG_NEIGHBOURS="1,2" (one before, two after) is the default since 2026-12-30, when it passed its rules
(docs/kpi/task-success-snapshot.md). "0,0" turns it off: the behaviour up to W22. It acts in naive_rag.retrieve(), so it
covers /ask, /ask_batched and the eval; the agent's search tool does not use it.
Clear the semantic cache after switching: python -m scripts.cache_admin clear
"""
from __future__ import annotations

import logging
import re
import time

logger = logging.getLogger(__name__)

SOURCE_CACHE_S = 300.0       # a document's chunk list is kept this long (same value as get_passage_context, W20)
MIN_OVERLAP = 8              # shorter repeats are ordinary text, not the chunker's overlap
_POSITION = re.compile(r":c(\d+)$")


def join_text(a: str, b: str, max_overlap: int = 120) -> str:
    """a + b, without the characters the chunker repeated at the start of b."""
    for n in range(min(len(a), len(b), max_overlap), MIN_OVERLAP - 1, -1):
        if a.endswith(b[:n]):
            return a + b[n:]
    return f"{a} {b}"


def _document(index, source: str, fresh: bool = False) -> list[dict]:
    """The document's live chunks in reading order, kept on the index object for SOURCE_CACHE_S seconds."""
    cache = index.__dict__.setdefault("_neighbour_cache", {})
    hit = cache.get(source)
    if hit and not fresh and time.monotonic() - hit[0] < SOURCE_CACHE_S:
        return hit[1]
    chunks = [c for c in index.source_chunks(source) if _POSITION.search(str(c.get("chunk_id", "")))]
    chunks.sort(key=lambda c: int(_POSITION.search(c["chunk_id"]).group(1)))
    cache[source] = (time.monotonic(), chunks)
    return chunks


def _locate(index, hit: dict) -> tuple[list[dict], int | None]:
    """(the hit's document, the hit's position in it). The kept list is read again when it doesn't hold this exact hit:
    the document was updated since, and old neighbours must not be joined to a new chunk."""
    for fresh in (False, True):
        doc = _document(index, hit["source"], fresh)
        for i, c in enumerate(doc):
            if c["chunk_id"] == hit["chunk_id"] and c["text"] == hit["text"]:
                return doc, i
    return doc, None


def add_neighbours(hits: list[dict], index, before: int, after: int) -> list[dict]:
    """The same hits, same order, each with its neighbouring chunks joined on. Never raises."""
    if not hits or (before <= 0 and after <= 0):
        return hits
    try:
        taken = {h["chunk_id"] for h in hits}
        out = []
        for h in hits:
            doc, pos = _locate(index, h)
            if pos is None:                                   # replaced by an update a moment ago: keep the hit as it is
                out.append(h)
                continue
            lo = hi = pos
            while pos - lo < before and lo > 0 and doc[lo - 1]["chunk_id"] not in taken:
                lo -= 1
                taken.add(doc[lo]["chunk_id"])
            while hi - pos < after and hi + 1 < len(doc) and doc[hi + 1]["chunk_id"] not in taken:
                hi += 1
                taken.add(doc[hi]["chunk_id"])
            text = doc[lo]["text"]
            for c in doc[lo + 1:hi + 1]:
                text = join_text(text, c["text"])
            out.append({**h, "text": text, "page_start": min(c["page_start"] for c in doc[lo:hi + 1]),
                        "page_end": max(c["page_end"] for c in doc[lo:hi + 1]),
                        "neighbours": [c["chunk_id"] for c in doc[lo:hi + 1] if c["chunk_id"] != h["chunk_id"]]})
        return out
    except Exception as e:  # noqa: BLE001 - the passages already found are still good
        logger.warning("neighbour lookup failed, answering from the plain passages: %s: %s", type(e).__name__, e)
        return hits
