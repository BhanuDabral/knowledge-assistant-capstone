"""src/rag/prompt.py — the grounded-prompt pieces of naive RAG (W6).

No imports from the rest of the project, so src/pipeline/llm.py can use it
without a circular import (src/rag/naive_rag.py imports llm).
"""
from __future__ import annotations

RAG_INSTRUCTIONS = (
    "Answer using ONLY the context passages below, taken from the IMDA, PDPC and MAS "
    "documents. Put the ids of the passages you used (the text in square brackets) in "
    "`sources`. If the passages do not contain the answer, say that you don't know and "
    "name the publication to check; do not answer from memory."
)


# W7: a streamed answer has no `sources` field (W6 measured: only 10/20 stream answers named a
# passage), so the streaming path asks for the ids inline instead. The tool-call path is unchanged.
RAG_INSTRUCTIONS_INLINE = (
    "Answer using ONLY the context passages below, taken from the IMDA, PDPC and MAS "
    "documents. After each fact, cite the id of the passage it comes from in square "
    "brackets, exactly as written above the passage, e.g. [feat-principles-final:p5:c12]. "
    "If the passages do not contain the answer, say that you don't know and name the "
    "publication to check; do not answer from memory."
)


# DR #2 (prompt v3): the v2 wording "say that you don't know and name the publication to check" made the model name
# whichever document it had just been shown, even an unrelated one (g019: EU AI Act fines → the Singapore GenAI
# framework; g020: 2026 PDPC fines → the PDPA Key Concepts guidelines). v3 names a document only if it is about the
# question, and sends out-of-scope questions to the official source in general terms. Selected together with
# data/prompt-v3.txt (Settings.prompt_version); v2 above stays the default until v3 is measured and adopted.
_DECLINE_V3 = (
    "If the passages do not contain the answer, say that you don't know; do not answer from memory. Name a document "
    "from the passages as the place to check only if that passage is about the question's topic; a passage that merely "
    "mentions a term does not count. If the question is outside these documents (for example another jurisdiction's "
    "law, or specific enforcement cases or fines), say so and point to the official source for that topic in general "
    "terms. Never state figures, names or penalties that are not in the passages."
)
RAG_INSTRUCTIONS_V3 = (
    "Answer using ONLY the context passages below, taken from the IMDA, PDPC and MAS "
    "documents. Put the ids of the passages you used (the text in square brackets) in "
    "`sources`. " + _DECLINE_V3
)
RAG_INSTRUCTIONS_INLINE_V3 = (
    "Answer using ONLY the context passages below, taken from the IMDA, PDPC and MAS "
    "documents. After each fact, cite the id of the passage it comes from in square "
    "brackets, exactly as written above the passage, e.g. [feat-principles-final:p5:c12]. " + _DECLINE_V3
)
# v3.1 (after the v3 runs, ADR 0001 §19): v3 removed the wrong redirects, but the model replied with a bare "I don't
# know." in all four out-of-scope answers: the pointer was optional wording, so it was dropped. v3.1 makes the
# decline a required two-part reply. Its examples are deliberately generic, not taken from g019/g020, so the prompt
# isn't tuned to the golden set.
_DECLINE_V3_1 = (
    "If the passages do not answer the question, do not answer from memory, and never state figures, names or "
    "penalties that are not in the passages. Decline in two sentences: first, say that the documents you cover do "
    "not answer the question; second, say where the user should look instead: a document from the passages only if "
    "that passage is about the question's topic, otherwise the kind of official source that would cover it (for "
    "example, a law's official text or the relevant regulator's website)."
)
RAG_INSTRUCTIONS_V3_1 = (
    "Answer using ONLY the context passages below, taken from the IMDA, PDPC and MAS "
    "documents. Put the ids of the passages you used (the text in square brackets) in "
    "`sources`. " + _DECLINE_V3_1
)
RAG_INSTRUCTIONS_INLINE_V3_1 = (
    "Answer using ONLY the context passages below, taken from the IMDA, PDPC and MAS "
    "documents. After each fact, cite the id of the passage it comes from in square "
    "brackets, exactly as written above the passage, e.g. [feat-principles-final:p5:c12]. " + _DECLINE_V3_1
)
INSTRUCTIONS = {"v2": (RAG_INSTRUCTIONS, RAG_INSTRUCTIONS_INLINE), "v3": (RAG_INSTRUCTIONS_V3, RAG_INSTRUCTIONS_INLINE_V3),
                "v3.1": (RAG_INSTRUCTIONS_V3_1, RAG_INSTRUCTIONS_INLINE_V3_1)}


def instructions_for(version: str = "v2", inline_citations: bool = False) -> str:
    """The grounding instruction for a prompt version. Versions without their own RAG wording (v1, none) use v2."""
    tool, inline = INSTRUCTIONS.get(version, INSTRUCTIONS["v2"])
    return inline if inline_citations else tool


def format_context(hits: list[dict]) -> str:
    """Each passage headed by its id, document and pages, so the model can cite it."""
    return "\n\n".join(
        f"[{h['chunk_id']}] ({h['source']}, p.{h['page_start']}"
        + (f"-{h['page_end']}" if h["page_end"] != h["page_start"] else "") + f")\n{h['text']}"
        for h in hits
    )


def rag_prompt(question: str, context: str, inline_citations: bool = False, version: str = "v2") -> str:
    """The user turn the model sees: instructions, passages, then the question.

    inline_citations (W7): for the streamed /ask answer, which has no `sources` field.
    version (DR #2): the prompt version (Settings.prompt_version); v2 unless prompt-v3.txt is selected.
    """
    instructions = instructions_for(version, inline_citations)
    return f"{instructions}\n\nCONTEXT:\n{context}\n\nQUESTION: {question}"
