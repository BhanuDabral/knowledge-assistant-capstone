# Runbook — Update a document in the knowledge base

from the W10 runs; every command below was run against `capstone_chunks_v2` on
> 29/11/2026 (output: `docs/kpi/wk10-update-console.txt`). Review before relying on it.

**When:** a source document changed (new version), a new document is added, or one is withdrawn.
**Time:** ~2 minutes per document. **Cost:** embeddings only (FSM-N05, 12 chunks: $0.00002).
**Needs:** repo root, `.venv` active, `.env` with `OPENAI_API_KEY`, `QDRANT_URL`, `QDRANT_API_KEY`,
`PIPELINE_RAG_INDEX=qdrant:capstone_chunks_v2`; the W8 ingest dependencies (`requirements-ingest.txt`).

## Steps

1. **Put the new version in `data/corpus/raw/`** under the **same file name** (the file name is the document's
   identity: payload `source`). A new name = a new document. If its date or version changed, update
   `data/corpus/metadata.json` and `data/corpus/SOURCES.md`.

2. **Dry run** (no embedding, no writes):
   ```bash
   python -m scripts.update_document "data/corpus/raw/MAS Notice FSM-N05.pdf" --dry-run
   ```
   Expect: `Dry run: would tombstone 12 chunks and insert 12 (...); cache cleared. Nothing written.`
   Stop if it reports a parse warning (e.g. a scanned PDF with no text layer).

3. **Run the update:**
   ```bash
   python -m scripts.update_document "data/corpus/raw/MAS Notice FSM-N05.pdf"
   ```
   It embeds the new version, inserts the new chunks, then tombstones exactly the chunks that were live before
   (`deleted_at` set, points kept), **clears the semantic cache** (even if a step fails), and appends a row to
   `docs/kb-changelog.md`. The document is never without a live version (DR #2 fix, ADR 0001 §19):
   - insert fails → nothing was tombstoned, any partial insert is deleted, the old version stays live;
   - tombstone fails → both versions are live and the error says "re-run the update": re-run it.
   (These failure paths are tested on an in-memory Qdrant and, on 29/12/2026, on the Qdrant Cloud cluster with
   throwaway collections: `python -m scripts.cloud_lifecycle_check`, report in `docs/eval/runs/m3-cloud-lifecycle.md`.)
   Expect:
   ```
   Tombstoned:    12 old chunks (kept, deleted_at set)
   Inserted:      12 new chunks  (0 PII flags, embed $0.00002, 4.4 s)
   Cache cleared: <n> entries
   ```
   Tombstoned = 0 means the file name is new (an add) or doesn't match the old one: check step 1.

4. **Verify**
   ```bash
   python -m scripts.cache_admin stats                       # entries 0 (or only questions asked since step 3)
   python -m scripts.cache_admin ask "<a question the change affects>" --no-cache   # answer reflects the new text
   python -m scripts.update_document "data/corpus/raw/MAS Notice FSM-N05.pdf" --history   # 1 more tombstoned version, 1 LIVE
   python scripts/measure_retrieval.py --modes dense         # golden hit@3 must stay 15/18 (unless the change explains it)
   ```

5. **If the API runs in a BM25 / hybrid mode** (`PIPELINE_RETRIEVAL` ≠ dense): restart it, so its in-memory BM25
   index is rebuilt without the old chunks. Dense (the default) needs nothing: the live filter runs in Qdrant.

6. **Commit the changelog** (`docs/kb-changelog.md`). Bump `KB_VERSION` in `src/ingest/pipeline.py` only for a
   re-index or a large corpus change (`YYYY-Q<N>`).

## Variants

- **Several documents at once:** `--keep-cache` on each, then clear **once** at the end. The script warns loudly
  while the cache is not cleared: every cached answer may quote the old text until you do.
  ```bash
  python -m scripts.update_document "data/corpus/raw/A.pdf" --keep-cache
  python -m scripts.update_document "data/corpus/raw/B.pdf" --keep-cache
  python -m scripts.cache_admin clear
  ```
- **Withdraw a document:** `python -m scripts.update_document "MAS Notice FSM-N05.pdf" --remove`
- **Full re-index** (new chunker or embedding model): `python scripts/ingest_corpus.py --collection <name> --recreate`.
  Without `--recreate`, a collection that has had updates is refused (its old tombstoned chunks and UUID-id
  replacements would mix with the new bulk ids).

## Rollback

```bash
python -m scripts.update_document "data/corpus/raw/MAS Notice FSM-N05.pdf" --history
#     12 chunks  tombstoned 2026-11-29 22:07:54  --restore 1795961274.099784
#     12 chunks  LIVE
python -m scripts.update_document "data/corpus/raw/MAS Notice FSM-N05.pdf" --restore 1795961274.099784
```
The chosen version's chunks lose their `deleted_at` first, then the chunks that were live are tombstoned (so the
rollback can itself be undone, and the document always has a live version), the cache is cleared, and the changelog records `restore <time>`. Then repeat step 4.

## Why it works this way

- **Tombstone, don't delete:** a past evaluation can be re-run against the KB as it was (`include_deleted=True`),
  and every update can be undone.
- **`IsEmptyCondition`, not `IsNullCondition`:** fresh chunks have *no* `deleted_at` field. IsNull matches only a field
  that is present and null, so on this collection it matched 0 of 5,230 live chunks.
- **Clear the cache on every update:** a cached answer is text, not a pointer to chunks. Tombstoning a chunk does
  not touch the answers already built from it (incident runbook: `wk10_incident_stale_cache.md`).
