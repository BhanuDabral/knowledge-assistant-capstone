"""src/rag/qdrant_store.py — Qdrant as the capstone's vector store (W7).

Replaces W6's in-memory NumPy matrix with a Qdrant collection: vectors persist on
Qdrant's side, search uses its HNSW index, and every chunk's metadata travels as
payload (ready for W8's filtering). W6's RagIndex stays as the reference backend.

Both backends expose the same small interface, so retrieval, the API and the eval
don't care which one they hold:
    index.meta          embedder / chunker / sizes (from the build)
    len(index)          number of chunks
    index.search(q, k)  top-k chunk dicts with a cosine "score"

Connection (Growth Guide order, plus an embedded mode for tests and offline use):
    QDRANT_URL + QDRANT_API_KEY   → Qdrant Cloud
    QDRANT_URL only               → a local Qdrant server (Docker)
    QDRANT_PATH                   → embedded, on-disk (no server)
    nothing set                   → error: the API never silently falls back

W10 — KB lifecycle (tombstones). A document update never deletes points: the old chunks get a
`deleted_at` timestamp (tombstone_source) and every search / scroll here excludes them with
IsEmptyCondition(deleted_at), which matches a field that is ABSENT, null or empty. Fresh chunks
carry no `deleted_at` at all, so IsNullCondition (present AND null) would match none of them: the
silent bug of W10 Day 2. include_deleted=True is the audit escape hatch (past KB states).
"""
from __future__ import annotations

import logging
import os
import time
import uuid
from dataclasses import dataclass, field

import numpy as np

logger = logging.getLogger(__name__)

QDRANT_PREFIX = "qdrant:"           # index spec "qdrant:<collection>" (API, eval, migration)
DEFAULT_COLLECTION = "capstone_chunks"
UPSERT_BATCH = 256
# W7, measured: with Qdrant's default search effort, HNSW missed the true top-2 for g019 on the
# W6 baseline collection (parity 19/20); hnsw_ef=256 restores 20/20 on both collections at the same
# ~106 ms median (the network dominates). Override with PIPELINE_QDRANT_HNSW_EF; 0 = exact search.
DEFAULT_HNSW_EF = 256
# Build settings copied into every point's payload, so a collection describes itself.
META_KEYS = ("embedder", "chunker", "chunk_size", "chunk_overlap", "scrubber", "parser")
# W8: payload fields that filters may use. Qdrant Cloud refuses a filter on a field without a
# payload index ("Index required but not found", met in W8 Track A Day 2), so upsert_index
# creates these for whichever fields the chunks carry (a W7-shaped index has only `source`).
PAYLOAD_INDEXES = {"source": "keyword", "publisher": "keyword", "doc_type": "keyword",
                   "language": "keyword", "year": "integer", "has_pii": "bool"}
# W10: the tombstone field. Indexed on every collection the app opens (Qdrant Cloud refuses a filter on
# an unindexed field), even before any chunk carries it.
LIFECYCLE_INDEXES = {"deleted_at": "float"}
HIT_KEYS = ("chunk_id", "source", "page_start", "page_end", "text")
EXTRA_HIT_KEYS = ("section_path", "publisher", "year")      # W8 collections only


def live_condition():
    """Not tombstoned: `deleted_at` absent, null or empty. IsEmpty, NOT IsNull (see the module docstring)."""
    from qdrant_client.models import IsEmptyCondition, PayloadField
    return IsEmptyCondition(is_empty=PayloadField(key="deleted_at"))


def build_filter(filters: dict | None, include_deleted: bool = False):
    """{"publisher": "MAS", "year": {"gte": 2024}} → a Qdrant Filter (all conditions must hold).

    W10: live chunks only, unless include_deleted. None when there is nothing to filter on.
    """
    from qdrant_client.models import FieldCondition, Filter, MatchValue, Range
    must = [] if include_deleted else [live_condition()]
    for key, value in (filters or {}).items():
        if isinstance(value, dict):
            must.append(FieldCondition(key=key, range=Range(**value)))
        else:
            must.append(FieldCondition(key=key, match=MatchValue(value=value)))
    return Filter(must=must) if must else None


def source_filter(source: str, live_only: bool = True):
    """The chunks of one document (payload `source` = its file name); live ones only by default."""
    return build_filter({"source": source}, include_deleted=not live_only)


def matches(chunk: dict, filters: dict | None) -> bool:
    """The same filter semantics in Python, for the NumPy backend (RagIndex.search)."""
    for key, value in (filters or {}).items():
        have = chunk.get(key)
        if isinstance(value, dict):
            if have is None or any(not {"gt": have > v, "gte": have >= v, "lt": have < v, "lte": have <= v}[op]
                                   for op, v in value.items()):
                return False
        elif have != value:
            return False
    return True


def search_params():
    """HNSW search effort (hnsw_ef) from PIPELINE_QDRANT_HNSW_EF; 0 means exact (brute-force) search."""
    from qdrant_client.models import SearchParams
    ef = int(os.environ.get("PIPELINE_QDRANT_HNSW_EF", DEFAULT_HNSW_EF))
    return SearchParams(exact=True) if ef == 0 else SearchParams(hnsw_ef=ef)


def get_client(location: str | None = None):
    """A QdrantClient from the environment, or `location` (e.g. ":memory:" in tests)."""
    from qdrant_client import QdrantClient
    if location:
        return QdrantClient(location=location)
    url, key, path = (os.environ.get(v, "").strip() for v in ("QDRANT_URL", "QDRANT_API_KEY", "QDRANT_PATH"))
    if url:
        return QdrantClient(url=url, api_key=key or None, timeout=30)
    if path:
        return QdrantClient(path=path)
    raise RuntimeError("Qdrant not configured: set QDRANT_URL (+ QDRANT_API_KEY for Qdrant Cloud) in .env")


@dataclass
class QdrantIndex:
    """A Qdrant collection behind the same interface as naive_rag.RagIndex."""
    client: object
    collection: str
    meta: dict = field(default_factory=dict)

    def __len__(self) -> int:
        """Live chunks (W10): tombstoned points are history, not part of the KB. count(live_only=False) for all."""
        return self.count()

    def search(self, query_vec: np.ndarray, k: int = 3, filters: dict | None = None,
               include_deleted: bool = False) -> list[dict]:
        """Qdrant's HNSW search; cosine scores, same hit shape as RagIndex.search.

        filters (W8): optional payload conditions, e.g. {"publisher": "MAS", "year": {"gte": 2024}}.
        include_deleted (W10): also return tombstoned chunks (audits of a past KB state only).
        """
        points = self.client.query_points(collection_name=self.collection, query=np.asarray(query_vec).tolist(),
                                          limit=k, with_payload=True, search_params=search_params(),
                                          query_filter=build_filter(filters, include_deleted)).points
        return [{**{key: p.payload[key] for key in HIT_KEYS},
                 **{key: p.payload[key] for key in EXTRA_HIT_KEYS if key in p.payload},
                 "score": round(float(p.score), 4)} for p in points]

    def all_chunks(self, include_deleted: bool = False) -> list[dict]:
        """Every live point's payload (no vectors), in point-id order: what W9's BM25 index is built from.

        W10: tombstoned chunks are left out (include_deleted=True keeps them). Ids are integers from the
        bulk ingest and UUIDs from later updates; integers sort first.
        """
        out, offset = [], None
        while True:
            points, offset = self.client.scroll(self.collection, limit=1000, offset=offset, with_payload=True,
                                                with_vectors=False, scroll_filter=build_filter(None, include_deleted))
            out.extend(points)
            if offset is None:
                break
        return [p.payload for p in sorted(out, key=_id_order)]

    def source_chunks(self, source: str) -> list[dict]:
        """W20: one document's live chunks (payload only), for get_passage_context. Read-only: a scroll with the
        indexed `source` filter (chunk_id has no payload index, and none is created: the live collection is not
        written to). Order is not guaranteed; the caller sorts by the chunk id's :cNN position."""
        keys = ["chunk_id", "source", "page_start", "page_end", "section_path", "text"]
        out, offset = [], None
        while True:
            points, offset = self.client.scroll(self.collection, limit=1000, offset=offset, with_payload=keys,
                                                with_vectors=False, scroll_filter=source_filter(source))
            out.extend(p.payload for p in points)
            if offset is None:
                break
        return out

    def count(self, source: str | None = None, live_only: bool = True) -> int:
        """Points in the collection (W10): live ones by default, optionally of one document."""
        flt = source_filter(source, live_only) if source else build_filter(None, include_deleted=not live_only)
        return self.client.count(self.collection, count_filter=flt, exact=True).count

    @classmethod
    def connect(cls, collection: str = DEFAULT_COLLECTION, client=None) -> "QdrantIndex":
        """Open an existing collection; its build settings come from a point's payload."""
        client = client or get_client()
        if not client.collection_exists(collection):
            raise RuntimeError(f"Qdrant collection {collection!r} not found; "
                               f"run: python scripts/migrate_to_qdrant.py --collection {collection}")
        ensure_lifecycle_index(client, collection)          # W10: the live filter needs it
        sample, _ = client.scroll(collection, limit=1, with_payload=True)
        meta = {k: sample[0].payload.get(k) for k in META_KEYS} if sample else {}
        meta["dim"] = client.get_collection(collection).config.params.vectors.size
        meta["backend"], meta["collection"] = "qdrant", collection
        return cls(client, collection, meta)


def _id_order(point):
    return (0, point.id, "") if isinstance(point.id, int) else (1, 0, str(point.id))


def upsert_index(index, collection: str, client=None, recreate: bool = False) -> "QdrantIndex":
    """Copy a built RagIndex (vectors + chunks) into a Qdrant collection. No re-embedding.

    Cosine distance (the W7 default: robust even if a vector weren't normalised).
    Point ids are the chunk positions, so re-running overwrites rather than duplicates.
    W10: a collection that has had document updates holds more points than one bulk ingest wrote
    (tombstoned chunks + UUID-id replacements). Overwriting ids 0..N there would leave the updated
    chunks live next to the new bulk ones, so that case is refused: use recreate=True.
    """
    from qdrant_client.models import Distance, PointStruct, VectorParams
    client = client or get_client()
    dim = int(index.vectors.shape[1])
    if recreate and client.collection_exists(collection):
        client.delete_collection(collection)
    if not client.collection_exists(collection):
        client.create_collection(collection, vectors_config=VectorParams(size=dim, distance=Distance.COSINE))
    existing = client.get_collection(collection).config.params.vectors.size
    if existing != dim:
        raise ValueError(f"collection {collection!r} has dim {existing}, index has {dim}: use recreate=True")
    n_points = client.count(collection, exact=True).count
    if n_points > len(index.chunks):
        raise ValueError(f"collection {collection!r} holds {n_points} points, more than the {len(index.chunks)} "
                         f"chunks being written (document updates since the last bulk ingest): use recreate=True")
    build = {k: index.meta[k] for k in META_KEYS if k in index.meta}
    ensure_payload_indexes(client, collection, index.chunks[0] if index.chunks else {})
    for start in range(0, len(index.chunks), UPSERT_BATCH):
        batch = range(start, min(start + UPSERT_BATCH, len(index.chunks)))
        client.upsert(collection, points=[
            PointStruct(id=i, vector=index.vectors[i].tolist(), payload={**index.chunks[i], **build})
            for i in batch], wait=True)
    return QdrantIndex.connect(collection, client)


def _schema_type(kind: str):
    from qdrant_client.models import PayloadSchemaType
    return {"keyword": PayloadSchemaType.KEYWORD, "integer": PayloadSchemaType.INTEGER,
            "bool": PayloadSchemaType.BOOL, "float": PayloadSchemaType.FLOAT}[kind]


def ensure_payload_indexes(client, collection: str, sample_chunk: dict) -> list[str]:
    """Create a payload index for every PAYLOAD_INDEXES field the chunks carry, plus the W10 lifecycle
    field. Returns the fields."""
    fields = [f for f in PAYLOAD_INDEXES if f in sample_chunk]
    for f in fields:
        client.create_payload_index(collection, field_name=f, field_schema=_schema_type(PAYLOAD_INDEXES[f]))
    ensure_lifecycle_index(client, collection)
    return fields


def ensure_lifecycle_index(client, collection: str) -> None:
    """Index `deleted_at` (W10) if it isn't yet: one cheap check when the app opens a collection."""
    if type(getattr(client, "_client", None)).__name__ == "QdrantLocal":
        return                                          # local mode ignores payload indexes (and warns)
    have = client.get_collection(collection).payload_schema or {}
    for f, kind in LIFECYCLE_INDEXES.items():
        if f not in have:
            client.create_payload_index(collection, field_name=f, field_schema=_schema_type(kind), wait=True)


# ─── W10: KB lifecycle ───────────────────────────────────────────────────────

def tombstone_source(client, collection: str, source: str, at: float | None = None) -> int:
    """Mark every LIVE chunk of `source` deleted (payload deleted_at = epoch seconds). Returns how many.

    Points stay in the collection (eval reproducibility, rollback, forensics). Only live chunks are
    matched, so a chunk tombstoned by an earlier update keeps its original timestamp.
    """
    flt = source_filter(source, live_only=True)
    n = client.count(collection, count_filter=flt, exact=True).count
    if n:
        client.set_payload(collection, payload={"deleted_at": at or time.time()}, points=flt, wait=True)
    return n


def upsert_chunks(client, collection: str, chunks: list[dict], vectors: np.ndarray,
                  extra_payload: dict | None = None) -> list[str]:
    """Insert new chunks (W10 updates) with no deleted_at, so they are live.

    Ids are random UUIDs: never one of the bulk ingest's integer ids, and never the id of an earlier
    version. (Ids derived from chunk id + ingested_at collided for two updates in the same second, and
    the upsert then overwrote the tombstoned version: caught by tests/test_tombstones.py.)

    All or nothing (DR #2): if a batch fails, the batches already written are deleted before the error is
    re-raised, so a failed update never leaves half a new version live. They were never a complete version,
    so there is no history to keep.
    """
    from qdrant_client.models import PointIdsList, PointStruct
    ids = [str(uuid.uuid4()) for _ in chunks]
    written = 0
    try:
        for start in range(0, len(chunks), UPSERT_BATCH):
            end = min(start + UPSERT_BATCH, len(chunks))
            client.upsert(collection, points=[
                PointStruct(id=ids[i], vector=np.asarray(vectors[i]).tolist(), payload={**chunks[i], **(extra_payload or {})})
                for i in range(start, end)], wait=True)
            written = end
    except Exception:
        if written:
            try:
                client.delete(collection, points_selector=PointIdsList(points=ids[:written]), wait=True)
            except Exception:                           # Qdrant itself is down: say exactly what is left behind
                logger.error("upsert failed and cleanup failed: %d partial new chunks remain live: %s",
                             written, ids[:written])
        raise
    return ids


def live_ids(client, collection: str, source: str) -> list:
    """Ids of the LIVE chunks of `source`: captured before an update so only those are tombstoned after."""
    out, offset = [], None
    while True:
        points, offset = client.scroll(collection, scroll_filter=source_filter(source, live_only=True), limit=1000,
                                       offset=offset, with_payload=False, with_vectors=False)
        out += [p.id for p in points]
        if offset is None:
            return out


def tombstone_points(client, collection: str, ids: list, at: float | None = None) -> int:
    """Tombstone exactly these points (deleted_at = epoch seconds). Returns how many."""
    if ids:
        client.set_payload(collection, payload={"deleted_at": at or time.time()}, points=ids, wait=True)
    return len(ids)


def open_index(spec: str, client=None):
    """'qdrant:<collection>' → QdrantIndex; anything else → a W6 NumPy index at that path prefix."""
    if spec.startswith(QDRANT_PREFIX):
        return QdrantIndex.connect(spec[len(QDRANT_PREFIX):] or DEFAULT_COLLECTION, client)
    from src.rag.naive_rag import load_index
    return load_index(spec)


def source_history(client, collection: str, source: str) -> list[dict]:
    """The versions of a document: [{deleted_at, chunks}] for each tombstone time (oldest first), then
    {deleted_at: None, chunks} for the live version."""
    from qdrant_client.models import FieldCondition, Filter, MatchValue
    flt = Filter(must=[FieldCondition(key="source", match=MatchValue(value=source))])
    counts: dict = {}
    offset = None
    while True:
        points, offset = client.scroll(collection, scroll_filter=flt, limit=1000, offset=offset,
                                       with_payload=["deleted_at"], with_vectors=False)
        for p in points:
            key = p.payload.get("deleted_at")
            counts[key] = counts.get(key, 0) + 1
        if offset is None:
            break
    dead = sorted(k for k in counts if k is not None)
    return [{"deleted_at": k, "chunks": counts[k]} for k in dead] + (
        [{"deleted_at": None, "chunks": counts[None]}] if None in counts else [])


def restore_version(client, collection: str, source: str, deleted_at: float) -> tuple[int, int]:
    """Roll a document back to the version tombstoned at `deleted_at` (from source_history).

    The chosen version's chunks lose their deleted_at first, then the chunks that were live before are
    tombstoned by id (so the rollback is itself reversible). This order never leaves the document with no live
    chunks; for one call both versions are live. Returns (retired, restored). Clear the semantic cache after.
    """
    from qdrant_client.models import FieldCondition, Filter, MatchValue, Range
    version = Filter(must=[FieldCondition(key="source", match=MatchValue(value=source)),
                           FieldCondition(key="deleted_at", range=Range(gte=deleted_at - 1e-3, lte=deleted_at + 1e-3))])
    n_version = client.count(collection, count_filter=version, exact=True).count
    if not n_version:
        raise ValueError(f"no chunks of {source!r} tombstoned at {deleted_at}; see source_history()")
    current = live_ids(client, collection, source)
    client.delete_payload(collection, keys=["deleted_at"], points=version, wait=True)
    return tombstone_points(client, collection, current), n_version
