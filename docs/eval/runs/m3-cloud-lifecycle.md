# M3 — KB lifecycle tests on Qdrant Cloud (2026-12-29)

Closes the ADR 0001 §19 item: the DR #2 update fix (insert → tombstone by id → clear cache in a finally) had only
been tested on an in-memory Qdrant. Here the same `tests/test_tombstones.py` ran against the Qdrant Cloud cluster in `.env`.

- **Command:** `python -m scripts.cloud_lifecycle_check` (sets `PIPELINE_LIFECYCLE_CLOUD=1` for pytest).
- **Isolation:** each test built its own throwaway collection (`lifecycle_test_<random>`) and deleted it afterwards.
  Fake embeddings: no OpenAI calls, $0. The live collection `capstone_chunks_v2` was only counted, never written.
- **Fault injection:** the same monkeypatches as offline (failed `upsert_chunks`, a failed second upsert batch, a
  failed `tombstone_points`, a query or count taken inside the write). The faults are simulated, but the reads and
  writes around them, and the checks after, went to the cloud server over the network.

## Result

| | |
|---|---|
| Tests | **18/18 passed** (7/7 of the failed-update-window tests) |
| pytest | 18 passed in 52.64s |
| Wall time | 54 s (the same file runs in about 6 s in memory: the time is the network round trips) |
| `capstone_chunks_v2` before | 5254 points, 5230 live |
| `capstone_chunks_v2` after | 5254 points, 5230 live — **unchanged** |
| Throwaway collections left | 0 |

| Test | Kind | Cloud |
|---|---|---|
| `test_isempty_matches_absent_field_and_isnull_does_not` | lifecycle (W10) | PASSED |
| `test_tombstone_marks_only_that_source_and_only_once` | lifecycle (W10) | PASSED |
| `test_search_and_all_chunks_skip_tombstoned_unless_asked` | lifecycle (W10) | PASSED |
| `test_update_replaces_live_chunks_and_clears_the_cache` | lifecycle (W10) | PASSED |
| `test_keep_cache_leaves_stale_entries_the_incident_scenario` | lifecycle (W10) | PASSED |
| `test_new_document_and_removal` | lifecycle (W10) | PASSED |
| `test_update_refuses_excluded_or_missing_files` | lifecycle (W10) | PASSED |
| `test_bulk_upsert_refuses_a_collection_with_updates` | lifecycle (W10) | PASSED |
| `test_mixed_int_and_uuid_ids_keep_a_stable_order` | lifecycle (W10) | PASSED |
| `test_history_and_restore_roll_an_update_back` | lifecycle (W10) | PASSED |
| `test_changelog_row` | no Qdrant (changelog text) | PASSED |
| `test_failed_insert_raises_to_the_caller` | failed-update window (DR #2) | PASSED |
| `test_failed_insert_leaves_the_old_version_live` | failed-update window (DR #2) | PASSED |
| `test_failed_insert_still_clears_the_cache` | failed-update window (DR #2) | PASSED |
| `test_concurrent_query_during_an_update_still_finds_the_document` | failed-update window (DR #2) | PASSED |
| `test_partial_insert_is_cleaned_up` | failed-update window (DR #2) | PASSED |
| `test_failed_tombstone_leaves_both_versions_live_says_so_and_clears_the_cache` | failed-update window (DR #2) | PASSED |
| `test_restore_never_leaves_the_document_without_live_chunks` | failed-update window (DR #2) | PASSED |

## What this does and does not show

- Shows: the update order, the all-or-nothing insert with clean-up, the "both are live; re-run the update" path,
  the cache clear in a `finally` and the restore order all behave the same on the cloud server as in memory, with
  `wait=True` writes visible to the next read.
- Does not show: a real network failure in the middle of an update (the faults are injected in code), or behaviour
  under load. The next real document update is still logged in `docs/kb-changelog.md` as usual.
