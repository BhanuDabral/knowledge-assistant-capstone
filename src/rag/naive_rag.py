"""src/rag/naive_rag.py — naive RAG for the capstone (W6).

The same pipeline as the W6 Track A notebook — chunk → embed → store → cosine
top-K → grounded prompt — placed in the capstone (Application Growth Guide).
No frameworks, no vector DB: an in-memory NumPy matrix (W7/W8 replace it).

Capstone changes from the guide's version, and why:
  • The corpus is 15 PDFs, not .md/.txt: text comes from pypdf, page by page,
    and every chunk keeps the PDF pages it spans, so retrieval can be checked
    against the golden set's cited pages.
  • Vectors are stored as a float32 .npy next to a small .json of chunk
    metadata. ~4,500 chunks × 1,536 floats as JSON would be over 100 MB.
  • Retrieval is one matrix-vector product, not a Python loop over chunks.
  • Generation stays in src/pipeline/llm.py (tool-calling Answer, prompt v2):
    retrieval only adds a context block to the question, so the API contract
    (ADR 0002, schema v1) is unchanged.

W10: rag_answer / rag_stream_answer check the semantic cache (src/rag/cache.py) first; the
question is embedded once and that vector serves the cache lookup and dense retrieval.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from src.pipeline.cost import compute_embed_cost_usd
from src.pipeline.llm import _client, ask_llm, stream_answer
from src.pipeline.models import Answer, Question
from src.pipeline.settings import Settings
from src.rag.prompt import format_context

logger = logging.getLogger(__name__)

EMBED_MODEL = "text-embedding-3-small"      # 1,536 dims, $0.02 per 1M tokens (the default)
# W7: the embedding models compared in the grid. "local:" models run on this machine (sentence-transformers):
# free per query and nothing leaves the machine. Install with: pip install -r requirements-local.txt
EMBED_MODELS = ("text-embedding-3-small", "text-embedding-3-large", "local:minilm")
LOCAL_MODELS = {"local:minilm": "sentence-transformers/all-MiniLM-L6-v2"}   # 384 dims
CHUNKERS = ("fixed", "sentence")
FAKE_DIM = 64                               # offline tests (PIPELINE_USE_FAKE=1)
EMBED_BATCH = 200                           # chunks per embeddings request
# SAFR v1.0 is superseded by v1.1 (data/corpus/SOURCES.md, note 2): keep the two from competing.
DEFAULT_EXCLUDE = frozenset({"SAFR.pdf"})
CORPUS_SUFFIXES = (".pdf", ".md", ".txt")


# ─── Chunking ────────────────────────────────────────────────────────────────

def chunk_text(text: str, size: int = 500, overlap: int = 50) -> list[tuple[int, str]]:
    """Sliding window over characters. Returns (start offset, chunk) pairs.

    Cuts mid-sentence on purpose (naive); W7 brings structure-aware chunking.
    """
    if size <= 0 or not 0 <= overlap < size:
        raise ValueError(f"need size > 0 and 0 <= overlap < size; got size={size}, overlap={overlap}")
    if len(text) <= size:
        return [(0, text)] if text.strip() else []
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if text[start:end].strip():
            chunks.append((start, text[start:end]))
        if end == len(text):
            break
        start = end - overlap
    return chunks


_SENTENCE_END = re.compile(r"(?<=[.!?])[\"')\]]*\s+(?=[\"'(\[]?[A-Z0-9])")


def chunk_sentences(text: str, size: int = 500) -> list[tuple[int, str]]:
    """W7 sentence-aware chunker: pack whole sentences into chunks of at most `size` characters.

    A sentence never straddles two chunks; one longer than `size` falls back to the
    sliding window. No overlap: chunks end on sentence boundaries. Returns (start, text)
    spans of the original text, like chunk_text, so page mapping works unchanged.
    """
    if size <= 0:
        raise ValueError(f"need size > 0; got {size}")
    bounds = [0] + [m.end() for m in _SENTENCE_END.finditer(text)] + [len(text)]
    spans = [(a, b) for a, b in zip(bounds, bounds[1:]) if text[a:b].strip()]
    chunks: list[tuple[int, str]] = []
    cur_start = cur_end = None

    def flush():
        if cur_start is not None and text[cur_start:cur_end].strip():
            chunks.append((cur_start, text[cur_start:cur_end].rstrip()))

    for a, b in spans:
        if b - a > size:                                     # one oversized sentence: window it
            flush(); cur_start = cur_end = None
            chunks.extend((a + off, t) for off, t in chunk_text(text[a:b], size, min(50, size // 10)))
            continue
        if cur_start is None:
            cur_start, cur_end = a, b
        elif b - cur_start <= size:
            cur_end = b
        else:
            flush(); cur_start, cur_end = a, b
    flush()
    return chunks


# ─── Corpus loading ──────────────────────────────────────────────────────────

def doc_slug(filename: str) -> str:
    """'FEAT Principles Final.pdf' -> 'feat-principles-final': a short, URL-safe document id."""
    return re.sub(r"[^a-z0-9]+", "-", Path(filename).stem.lower()).strip("-")


def read_pages(path: Path) -> list[str]:
    """Text of each page, whitespace collapsed. A .md/.txt file is one 'page'."""
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader
        return [" ".join((page.extract_text() or "").split()) for page in PdfReader(str(path)).pages]
    return [" ".join(path.read_text(encoding="utf-8").split())]


def chunk_document(filename: str, pages: list[str], size: int, overlap: int,
                   chunker: str = "fixed") -> list[dict]:
    """Join a document's pages, chunk the whole text, and record the pages each chunk spans."""
    starts, parts, pos = [], [], 0
    for text in pages:
        starts.append(pos)
        parts.append(text)
        pos += len(text) + 1                                   # +1 for the joining space
    full = " ".join(parts)
    page_ends = [s + len(t) for s, t in zip(starts, parts)]

    def page_at(offset: int) -> int:                           # 1-based PDF page holding `offset`
        for i, end in enumerate(page_ends):
            if offset < end + 1:
                return i + 1
        return len(pages)

    slug = doc_slug(filename)
    chunks = []
    spans = chunk_sentences(full, size) if chunker == "sentence" else chunk_text(full, size, overlap)
    for idx, (start, text) in enumerate(spans):
        first, last = page_at(start), page_at(start + len(text) - 1)
        chunks.append({"chunk_id": f"{slug}:p{first}:c{idx}", "source": filename,
                       "page_start": first, "page_end": last, "text": text})
    return chunks


def load_corpus(corpus_dir: str | Path, size: int = 500, overlap: int = 50,
                exclude: frozenset[str] = DEFAULT_EXCLUDE, chunker: str = "fixed") -> list[dict]:
    """Chunk every PDF / .md / .txt in corpus_dir (sorted, so ids are stable)."""
    chunks = []
    for path in sorted(Path(corpus_dir).iterdir()):
        if path.suffix.lower() not in CORPUS_SUFFIXES or path.name in exclude:
            continue
        chunks.extend(chunk_document(path.name, read_pages(path), size, overlap, chunker))
    return chunks


# ─── Embedding ───────────────────────────────────────────────────────────────

def _normalise(m: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    return (m / np.where(norms == 0, 1.0, norms)).astype(np.float32)


def fake_embed(texts: list[str]) -> np.ndarray:
    """Deterministic offline embedding: hashed bag of words. Shared words → higher cosine."""
    m = np.zeros((len(texts), FAKE_DIM), dtype=np.float32)
    for i, t in enumerate(texts):
        for w in re.findall(r"[a-z0-9]+", t.lower()):
            m[i, int(hashlib.md5(w.encode()).hexdigest(), 16) % FAKE_DIM] += 1.0
    return _normalise(m)


_local_models: dict = {}


def embed_local(texts: list[str], model: str) -> np.ndarray:
    """Local sentence-transformers embedding, loaded once and cached (W7). Unit-norm, so cosine = dot."""
    if model not in _local_models:
        from sentence_transformers import SentenceTransformer       # heavy import: only when used
        _local_models[model] = SentenceTransformer(LOCAL_MODELS[model])
    vecs = _local_models[model].encode(texts, normalize_embeddings=True, show_progress_bar=False, batch_size=64)
    return _normalise(np.asarray(vecs, dtype=np.float32))


async def embed_texts(texts: list[str], settings: Settings,
                      model: str = EMBED_MODEL) -> tuple[np.ndarray, float]:
    """Embed in batches. Returns (unit-norm float32 matrix, cost in USD)."""
    if settings.use_fake:
        return fake_embed(texts), 0.0
    if model in LOCAL_MODELS:                                # W7: on this machine, $0
        return await asyncio.to_thread(embed_local, texts, model), 0.0
    client, rows, tokens = _client(settings), [], 0
    for i in range(0, len(texts), EMBED_BATCH):
        resp = await client.embeddings.create(model=model, input=texts[i:i + EMBED_BATCH])
        rows.extend(item.embedding for item in resp.data)
        tokens += resp.usage.prompt_tokens if resp.usage else 0
    return _normalise(np.array(rows, dtype=np.float32)), compute_embed_cost_usd(model, tokens)


# ─── The index: vectors + chunk metadata ─────────────────────────────────────

@dataclass
class RagIndex:
    vectors: np.ndarray                      # (n_chunks, dim), unit norm
    chunks: list[dict]                       # same order as vectors; no vectors inside
    meta: dict = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.chunks)

    def search(self, query_vec: np.ndarray, k: int = 3, filters: dict | None = None) -> list[dict]:
        """Linear scan (W6). QdrantIndex (W7, src/rag/qdrant_store.py) offers the same method.

        filters (W8): the same payload conditions QdrantIndex.search takes, applied in Python.
        """
        if not filters:
            return top_k(query_vec, self, k)
        from src.rag.qdrant_store import matches
        keep = [i for i, c in enumerate(self.chunks) if matches(c, filters)]
        if not keep:
            return []
        scores = self.vectors[keep] @ query_vec
        best = np.argsort(scores)[::-1][:k]
        return [{**self.chunks[keep[i]], "score": round(float(scores[i]), 4)} for i in best]

    def source_chunks(self, source: str) -> list[dict]:
        """W20: one document's chunks, for get_passage_context (QdrantIndex offers the same method)."""
        return [c for c in self.chunks if c.get("source") == source and not c.get("deleted_at")]


async def build_index(corpus_dir: str | Path, settings: Settings, size: int = 500, overlap: int = 50,
                      exclude: frozenset[str] = DEFAULT_EXCLUDE, model: str = EMBED_MODEL,
                      chunker: str = "fixed") -> RagIndex:
    """Chunk the corpus and embed every chunk. The one-off, index-time pass."""
    if model not in EMBED_MODELS or chunker not in CHUNKERS:
        raise ValueError(f"model must be one of {EMBED_MODELS}, chunker one of {CHUNKERS}")
    t0 = time.perf_counter()
    chunks = load_corpus(corpus_dir, size, overlap, exclude, chunker)
    if not chunks:
        raise ValueError(f"no chunks: is {corpus_dir} empty?")
    vectors, cost = await embed_texts([c["text"] for c in chunks], settings, model)
    meta = {
        "embedder": "fake" if settings.use_fake else model, "dim": int(vectors.shape[1]),
        "chunker": chunker, "chunk_size": size, "chunk_overlap": overlap if chunker == "fixed" else 0,
        "n_chunks": len(chunks),
        "documents": sorted({c["source"] for c in chunks}), "excluded": sorted(exclude),
        "embed_cost_usd": round(cost, 6), "build_seconds": round(time.perf_counter() - t0, 1),
    }
    return RagIndex(vectors, chunks, meta)


def save_index(index: RagIndex, prefix: str | Path) -> tuple[Path, Path]:
    """Write <prefix>.npy (vectors) and <prefix>.json (meta + chunks)."""
    prefix = Path(prefix)
    prefix.parent.mkdir(parents=True, exist_ok=True)
    npy, js = prefix.with_suffix(".npy"), prefix.with_suffix(".json")
    np.save(npy, index.vectors)
    js.write_text(json.dumps({"meta": index.meta, "chunks": index.chunks}, ensure_ascii=False), encoding="utf-8")
    return npy, js


def load_index(prefix: str | Path) -> RagIndex:
    """Load an index saved by save_index; checks that vectors and chunks line up."""
    prefix = Path(prefix)
    vectors = np.load(prefix.with_suffix(".npy"))
    data = json.loads(prefix.with_suffix(".json").read_text(encoding="utf-8"))
    if len(data["chunks"]) != vectors.shape[0]:
        raise ValueError(f"{prefix}: {len(data['chunks'])} chunks but {vectors.shape[0]} vectors")
    return RagIndex(vectors, data["chunks"], data["meta"])


# ─── Retrieval ───────────────────────────────────────────────────────────────

def top_k(query_vec: np.ndarray, index: RagIndex, k: int = 3) -> list[dict]:
    """Cosine = dot product on unit vectors: one matrix-vector product scores every chunk."""
    scores = index.vectors @ query_vec
    best = np.argsort(scores)[::-1][:k]
    return [{**index.chunks[i], "score": round(float(scores[i]), 4)} for i in best]


def _check_embedder(index, settings: Settings) -> str:
    model = index.meta.get("embedder") or EMBED_MODEL        # W10: a collection started empty records none
    if (model == "fake") != settings.use_fake:
        raise ValueError(f"index embedder {model!r} doesn't match use_fake={settings.use_fake}")
    return model


async def embed_question(question: str, index, settings: Settings) -> tuple[np.ndarray, float]:
    """The question's vector, with the index's embedding model, and its cost (W10: shared by cache + retrieval)."""
    model = _check_embedder(index, settings)
    vecs, cost = await embed_texts([question], settings, model=EMBED_MODEL if model == "fake" else model)
    return vecs[0], cost


async def retrieve(question: str, index, settings: Settings, k: int = 3,
                   query_vec: np.ndarray | None = None) -> tuple[list[dict], float]:
    """Search, then join each hit's neighbouring chunks to it (settings.rag_neighbours; (0, 0) = off)."""
    hits, cost = await _search(question, index, settings, k, query_vec)
    if any(settings.rag_neighbours):
        from src.rag.neighbours import add_neighbours
        hits = await asyncio.to_thread(add_neighbours, hits, index, *settings.rag_neighbours)
    return hits, cost


async def _search(question: str, index, settings: Settings, k: int = 3,
                  query_vec: np.ndarray | None = None) -> tuple[list[dict], float]:
    """Embed the question (same model as the index) and return (top-K hits, embedding cost).

    W9: settings.retrieval_mode picks the strategy (src/rag/retrieval.py); "dense" is W6–W8 unchanged.
    W10: query_vec, when the caller already embedded the question (for the cache), is reused: cost 0.
    Tombstoned chunks never come back: QdrantIndex.search filters them out (src/rag/qdrant_store.py).
    """
    _check_embedder(index, settings)
    mode = settings.retrieval_mode
    if mode == "bm25":                                  # keyword search needs no embedding
        from src.rag.retrieval import ranked_async
        return (await ranked_async(question, None, index, mode))[:k], 0.0
    cost = 0.0
    if query_vec is None:
        query_vec, cost = await embed_question(question, index, settings)
    if mode == "dense":                                 # RagIndex (NumPy) or QdrantIndex: same interface
        # W22: in a thread, like the other modes. QdrantClient blocks on the network (~110 ms), and called directly
        # here it froze the event loop, so every other user's request waited (docs/wk22-load-test.md)
        return await asyncio.to_thread(index.search, query_vec, k), cost
    from src.rag.retrieval import ranked_async
    return (await ranked_async(question, query_vec, index, mode))[:k], cost


# ─── Generation ──────────────────────────────────────────────────────────────

def cited_sources(answer: Answer, hits: list[dict]) -> list[str]:
    """The ids the model cited, kept only if they were actually retrieved (no invented citations)."""
    retrieved = {h["chunk_id"] for h in hits}
    kept = [s.strip("[] ") for s in answer.sources if s.strip("[] ") in retrieved]
    dropped = [s for s in answer.sources if s.strip("[] ") not in retrieved]
    if dropped:
        logger.info("dropped %d cited source(s) not in the retrieved set: %s", len(dropped), dropped)
    return list(dict.fromkeys(kept))


def cited_in_text(text: str, hits: list[dict]) -> list[str]:
    """Chunk ids written in the answer text as [id], kept only if retrieved (a stream has no sources field)."""
    retrieved = {h["chunk_id"] for h in hits}
    return list(dict.fromkeys(m for m in re.findall(r"\[([^\[\]]+)\]", text) if m.strip() in retrieved))


@dataclass
class RagResult:
    answer: Answer
    hits: list[dict]
    embed_cost_usd: float
    latency_s: float
    # W10: semantic cache (Layer 1) and LLM usage (Layer 2: cached_tokens)
    cache_hit: bool = False
    cache_similarity: float | None = None
    cache_matched: str | None = None
    usage: dict = field(default_factory=dict)


def _cache_on(settings: Settings, use_cache: bool | None) -> bool:
    """use_cache overrides settings.cache_enabled; the eval scripts pass False so every run is fresh."""
    return settings.cache_enabled if use_cache is None else use_cache


async def cache_lookup(question: str, index, settings: Settings, kind: str) -> tuple[np.ndarray, float, dict | None]:
    """Embed the question once and look it up in the semantic cache. Returns (vector, embed cost, hit or None)."""
    from src.rag import cache
    vec, cost = await embed_question(question, index, settings)
    hit = await asyncio.to_thread(cache.lookup, vec, settings.cache_threshold, settings.cache_db, kind, True,
                                  question if settings.cache_guard else None)
    if hit:
        logger.info("cache hit (%s)  similarity=%.4f  matched=%r", kind, hit["similarity"], hit["matched_question"][:80])
    return vec, cost, hit


async def cache_store(question: str, vec: np.ndarray, answer_text: str, hits: list[dict], settings: Settings,
                      kind: str) -> None:
    from src.rag import cache
    await asyncio.to_thread(cache.put, question, vec, answer_text, settings.cache_db, kind, hits)


async def rag_answer(question: str, index: RagIndex, settings: Settings, k: int = 3,
                     use_cache: bool | None = None) -> RagResult:
    """retrieve → grounded prompt → tool-calling Answer. What /ask_batched and the eval both call.

    W10: cache-first. On a hit (cosine ≥ settings.cache_threshold) the stored Answer comes back without
    retrieval or an LLM call, and costs only the question's embedding. On a miss the full pipeline runs,
    reusing that embedding for dense retrieval, and the answer is stored.
    """
    t0 = time.perf_counter()
    vec, embed_cost = None, 0.0
    if _cache_on(settings, use_cache):
        vec, embed_cost, hit = await cache_lookup(question, index, settings, "answer")
        if hit:
            answer = Answer.model_validate_json(hit["answer"])
            answer.cost_usd, answer.retries = embed_cost, 0
            return RagResult(answer, hit["hits"], embed_cost, time.perf_counter() - t0, cache_hit=True,
                             cache_similarity=hit["similarity"], cache_matched=hit["matched_question"])
    hits, retrieve_cost = await retrieve(question, index, settings, k, query_vec=vec)
    embed_cost += retrieve_cost
    answer = await ask_llm(Question(question=question), settings, context=format_context(hits))
    answer.sources = cited_sources(answer, hits)
    answer.cost_usd += embed_cost                            # the query embedding is part of the bill
    if vec is not None:
        await cache_store(question, vec, answer.model_dump_json(), hits, settings, "answer")
    return RagResult(answer, hits, embed_cost, time.perf_counter() - t0, usage=dict(answer._usage))


async def ask_rag(question: str, index: RagIndex, settings: Settings, k: int = 3,
                  use_cache: bool | None = None) -> RagResult:
    """The M2 brief's entry point: ask one question, get a grounded answer with its sources.

    Same pipeline as rag_answer (the name the API and the eval have used since W6): cache check →
    retrieve top-k → passages in the prompt → tool-calling Answer. result.answer.sources holds the
    chunk ids the answer cites (invented ids are dropped); result.hits holds the retrieved passages
    with source and page span.
    """
    return await rag_answer(question, index, settings, k=k, use_cache=use_cache)


def passages_footer(hits: list[dict], cached: dict | None = None) -> str:
    """What /ask appends after the streamed answer: the passages it was given (a stream has no sources
    field). W10: on a cache hit, says so first, with the similarity and the question first asked."""
    lines = ["\n\n---"]
    if cached is not None:
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(cached["created_ts"]))
        lines.append(f"Served from the semantic cache (similarity {cached['similarity']:.3f}; first asked as "
                     f"\"{cached['matched_question']}\" on {when}). Passages it was answered from:")
    else:
        lines.append("Retrieved passages:")
    lines += [f"- [{h['chunk_id']}] {h['source']}, p.{h['page_start']}"
              + (f"-{h['page_end']}" if h["page_end"] != h["page_start"] else "") + f" (score {h['score']:.2f})"
              for h in hits]
    return "\n".join(lines)


async def rag_stream_answer(question: str, index: RagIndex, settings: Settings, k: int = 3,
                            use_cache: bool | None = None) -> RagResult:
    """What POST /ask does (retrieve → stream the grounded answer), collected into one Answer for the eval.

    W10: the same cache-first logic as rag_answer, on the "stream" kind of entry (the text /ask streams).
    """
    t0 = time.perf_counter()
    vec, embed_cost = None, 0.0
    if _cache_on(settings, use_cache):
        vec, embed_cost, hit = await cache_lookup(question, index, settings, "stream")
        if hit:
            answer = Answer(content=hit["answer"], sources=[h["chunk_id"] for h in hit["hits"]
                                                            if f"[{h['chunk_id']}]" in hit["answer"]],
                            cost_usd=embed_cost, schema_version="v1")
            return RagResult(answer, hit["hits"], embed_cost, time.perf_counter() - t0, cache_hit=True,
                             cache_similarity=hit["similarity"], cache_matched=hit["matched_question"])
    hits, retrieve_cost = await retrieve(question, index, settings, k, query_vec=vec)
    embed_cost += retrieve_cost
    costs: list[float] = []
    text = "".join([tok async for tok in stream_answer(question, settings, context=format_context(hits),
                                                        on_cost=costs.append)])
    answer = Answer(content=text.strip(), sources=cited_in_text(text, hits),
                    cost_usd=sum(costs) + embed_cost, schema_version="v1")
    if vec is not None and answer.content:
        await cache_store(question, vec, answer.content, hits, settings, "stream")
    return RagResult(answer, hits, embed_cost, time.perf_counter() - t0)
