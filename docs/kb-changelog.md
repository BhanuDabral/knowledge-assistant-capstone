# KB changelog

One row per document update, appended by `scripts/update_document.py` (W10). Tombstoned chunks stay in Qdrant
with a `deleted_at` timestamp; see `docs/runbooks/document_update.md` to roll an update back.

| When (local) | Collection | Document | Action | Tombstoned | Inserted | Cache cleared | kb_version |
|---|---|---|---|---|---|---|---|
| 2026-11-29 22:07 | capstone_chunks_v2 | MAS Notice FSM-N05.pdf | replace | 12 | 12 | 0 | 2026-Q4 |
| 2026-11-29 22:08 | capstone_chunks_v2 | MAS Notice FSM-N05.pdf | replace | 12 | 12 | 1 | 2026-Q4 |
| 2026-11-29 22:08 | capstone_chunks_v2 | MAS Notice FSM-N05.pdf | restore 1795961274.099784 | 12 | 12 | 1 | — |
