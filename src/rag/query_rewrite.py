"""src/rag/query_rewrite.py — W9 Stretch: ONE query-rewriting technique, HyDE.

Chosen from the W9 failure analysis (docs/wk9-failure-analysis.md): the two genuine retrieval
failures (g008, g017) are vocabulary gaps. The question asks what Veritas was "created to perform";
the source says "to help organisations apply the Principles". The Growth Guide's table maps that
pattern to HyDE: the LLM writes a plausible answer, which uses document-like vocabulary, and that
answer is embedded instead of the question.

    question → gpt-4o-mini drafts a hypothetical passage → embed it → dense search
               (BM25 and the cross-encoder still use the original question)

Not wired into the app: this module is measured by scripts/measure_retrieval.py --hyde and only
becomes a retrieval mode if it earns a KEEP verdict (docs/wk9-query-rewrite-trial.md).
"""
from __future__ import annotations

from src.pipeline.cost import compute_cost_usd
from src.pipeline.llm import _client
from src.pipeline.settings import Settings
from src.rag.naive_rag import EMBED_MODEL, embed_texts

HYDE_MODEL = "gpt-4o-mini"
HYDE_TEMPERATURE = 0.3
# The Growth Guide's prompt, plus one line of domain context so the draft sounds like the corpus
# (Singapore regulator guidance) rather than a generic web answer.
HYDE_PROMPT = ("Write a plausible one-paragraph answer to this question, in the style of Singapore AI and "
               "data-governance guidance from IMDA, PDPC or MAS. Don't hedge.\n\nQuestion: {q}\n\n"
               "Hypothetical answer:")


async def hyde_passage(question: str, settings: Settings) -> tuple[str, float]:
    """The hypothetical answer and its cost. It may be factually wrong: only its wording is used."""
    client = _client(settings)
    resp = await client.chat.completions.create(
        model=HYDE_MODEL, temperature=HYDE_TEMPERATURE, max_tokens=220,
        messages=[{"role": "user", "content": HYDE_PROMPT.format(q=question)}])
    usage = resp.usage
    cost = compute_cost_usd(HYDE_MODEL, usage.prompt_tokens, usage.completion_tokens) if usage else 0.0
    return resp.choices[0].message.content.strip(), cost


async def hyde_vector(question: str, settings: Settings, model: str = EMBED_MODEL):
    """(embedding of the hypothetical passage, total cost, the passage)."""
    passage, cost = await hyde_passage(question, settings)
    vecs, embed_cost = await embed_texts([passage], settings, model)
    return vecs[0], cost + embed_cost, passage
