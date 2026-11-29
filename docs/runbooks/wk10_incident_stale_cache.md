# Incident: stale answer from the semantic cache after a document update

> Drafted by Claude Code for the W10 activity — review and reword. Every command was rehearsed end to end on
> 29/11/2026 in an isolated drill collection: `docs/runbooks/wk10_incident_drill.txt`.

**Summary:** the assistant serves an old version of a document's content after the document was updated,
because the semantic cache was not cleared.

## Symptoms
- An answer matches the **old** version of a recently updated document (parental leave "6 weeks paid + 6 unpaid";
  the policy says 12 + 4 since Friday).
- In the UI the answer's footer reads `Served from the semantic cache (similarity …; first asked as "…" on <date
  before the update>)`.
- Only some users see it: wordings within 0.95 of a cached question get the old answer, others get the new one.
- `update_document.py` reported success: the KB itself is fine.
- **Not this incident** if the old content comes back with `--no-cache` too (D2): that's an ingestion or tombstone fault.

## Likely root cause
The semantic cache (`data/cache.db`) stores answer **text** written before the update. Tombstoning chunks does not
touch answers already built from them. Friday's update ran with `--keep-cache` (batch mode) and the closing
`cache_admin clear` never happened. Questions at cosine ≥ 0.95 to a cached question get the old answer back
without retrieval running.

## Diagnose (repo root, `.venv` active)
**D1** Reproduce on the UI's path (`--stream`; drop it for `/ask_batched` clients):
```bash
python -m scripts.cache_admin ask "<user's exact question>" --stream
```
Expect `cache_hit: True`, `cache_similarity` ≥ 0.95, the **old** content.

**D2** Same question, cache bypassed:
```bash
python -m scripts.cache_admin ask "<user's exact question>" --stream --no-cache
```
Expect the **new** content. Old content here = not the cache: go to D3, then `document_update.md`.

**D3** Was the old version tombstoned, and when?
```bash
python -m scripts.update_document "data/corpus/raw/parental_leave_policy.md" --history
```
Expect one version `tombstoned <Friday time>` and one `LIVE`. No tombstoned version, or two live groups → tombstone
failure (is the live filter `IsEmptyCondition`?).

**D4** Which cached entries predate it?
```bash
python -m scripts.cache_admin entries --like "parental leave"
```
Expect entries `created` before the D3 tombstone time: these are stale.

**D5** How?
```bash
grep parental_leave docs/kb-changelog.md
```
Expect Friday's row to say `NO (--keep-cache)`.

## Fix
```bash
python -m scripts.cache_admin clear     # the WHOLE cache: answers to other questions may quote the old text too
python -m scripts.cache_admin stats     # expect: entries 0
```
Nothing else. Don't re-ingest and don't touch Qdrant: D2 showed the KB is right. No restart: the API reads the
cache file on every request.

## Verify
1. D1 again → `cache_hit: False` and the **new** content.
2. D1 once more → `cache_hit: True`, similarity 1.0, new content (the fresh answer is now the cached one).
3. In the UI: the footer says `Retrieved passages:` (not `Served from the semantic cache`), and the answer has the new figures.

## Post-incident actions
1. **Make invalidation independent of the operator** (code, W11). Every update path, `--keep-cache` included, writes a
   `kb_changed_at` stamp into the cache database. `cache.lookup` never serves an entry created before it.
   `--keep-cache` then only delays the clean-up and cannot leave stale answers live. Flip
   `tests/test_tombstones.py::test_keep_cache_leaves_stale_entries_the_incident_scenario` to expect a miss.
2. **CI check:** fail any script or workflow that runs `update_document.py --keep-cache` without a later
   `python -m scripts.cache_admin clear` in the same file. (Clear-on-update is already the default since W10.)
3. **Users, today:** post in the HR channel. The assistant gave the pre-Friday figure; the policy is 12 weeks paid +
   4 unpaid; it is fixed. Ask the HR partner for the six people, apologise, and ask them to re-check anything
   decided or passed on from the old answer.
4. **Monitoring:** (a) alert when the newest changelog row says `NO (--keep-cache)` and the cache was not cleared
   within 15 minutes; (b) daily, replay 20 sampled cache hits with `--no-cache` and alert on any difference;
   (c) alert if the hit rate exceeds 90 % over an hour (invalidation probably not firing).
5. **Runbook:** in `document_update.md`, end the batch variant with `cache_admin stats` and check that the newest
   entry was created after the update.

## Time budget
Diagnosis ~8 min · fix ~2 min · verification ~3 min · user communication and follow-ups ~15 min · **≈ 30 min**.
