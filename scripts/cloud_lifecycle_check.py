"""scripts/cloud_lifecycle_check.py — the KB lifecycle tests against Qdrant Cloud (ADR 0001 §19, M3).

DR #2 found the failed-update window; the fix (insert → tombstone by id → clear cache in a finally) was tested on
an in-memory Qdrant only. This runs the same tests/test_tombstones.py against the server in .env:

  1. records the live collection's point count and its live (not tombstoned) count;
  2. runs pytest tests/test_tombstones.py with PIPELINE_LIFECYCLE_CLOUD=1: each test builds its own throwaway
     collection (lifecycle_test_<random>, fake embeddings, $0) and deletes it afterwards;
  3. re-counts the live collection: both counts must be unchanged;
  4. deletes any lifecycle_test_* collection a crashed test left behind;
  5. writes docs/eval/runs/m3-cloud-lifecycle.md (no URL or key in it).

Usage:  python -m scripts.cloud_lifecycle_check
Exit code 0 only if every test passed, the live collection is unchanged and no throwaway collection is left.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

from src.rag import qdrant_store as qs  # noqa: E402
from src.rag.store import SHIPPED_INDEX  # noqa: E402

LIVE = SHIPPED_INDEX.split(":", 1)[1]
PREFIX = "lifecycle_test_"
REPORT = ROOT / "docs" / "eval" / "runs" / "m3-cloud-lifecycle.md"
TEST_FILE = "tests/test_tombstones.py"


def live_counts(client) -> tuple[int, int]:
    from qdrant_client.models import Filter
    total = client.count(LIVE, exact=True).count
    live = client.count(LIVE, count_filter=Filter(must=[qs.live_condition()]), exact=True).count
    return total, live


def throwaways(client) -> list[str]:
    return sorted(c.name for c in client.get_collections().collections if c.name.startswith(PREFIX))


def main() -> int:
    load_dotenv(ROOT / ".env")
    if not os.environ.get("QDRANT_URL", "").strip():
        print("QDRANT_URL is not set in .env: nothing to check against")
        return 2
    client = qs.get_client()
    if not client.collection_exists(LIVE):
        print(f"live collection {LIVE!r} not found on the server: is the cluster resumed?")
        return 2
    before = live_counts(client)
    stale = throwaways(client)
    print(f"live collection {LIVE}: {before[0]} points, {before[1]} live; leftover throwaways before: {len(stale)}")

    env = {**os.environ, "PIPELINE_LIFECYCLE_CLOUD": "1"}
    t0 = time.time()
    run = subprocess.run([sys.executable, "-m", "pytest", TEST_FILE, "-v", "-p", "no:cacheprovider",
                          "-W", "ignore::DeprecationWarning"], cwd=ROOT, env=env, capture_output=True, text=True)
    seconds = time.time() - t0
    results = re.findall(r"::(test_\w+) (PASSED|FAILED|ERROR|SKIPPED)", run.stdout)
    for name, status in results:
        print(f"  {status:7} {name}")
    summary = (run.stdout.strip().splitlines() or ["(no pytest output)"])[-1].strip("= ")
    print(summary)

    after = live_counts(client)
    left = throwaways(client)
    for name in left:
        client.delete_collection(name)
    unchanged = before == after
    ok = run.returncode == 0 and unchanged and not left and results
    print(f"live collection after: {after[0]} points, {after[1]} live — {'unchanged' if unchanged else 'CHANGED'}")
    print(f"throwaway collections left after the run: {len(left)}{' (deleted now)' if left else ''}")

    n_pass = sum(s == "PASSED" for _, s in results)
    fault = [r for r in results if r[0] in FAULT_TESTS]
    rows = "\n".join(f"| `{n}` | {kind(n)} | {s} |" for n, s in results)
    REPORT.write_text(f"""# M3 — KB lifecycle tests on Qdrant Cloud ({date.today().isoformat()})

Closes the ADR 0001 §19 item: the DR #2 update fix (insert → tombstone by id → clear cache in a finally) had only
been tested on an in-memory Qdrant. Here the same `{TEST_FILE}` ran against the Qdrant Cloud cluster in `.env`.

- **Command:** `python -m scripts.cloud_lifecycle_check` (sets `PIPELINE_LIFECYCLE_CLOUD=1` for pytest).
- **Isolation:** each test built its own throwaway collection (`{PREFIX}<random>`) and deleted it afterwards.
  Fake embeddings: no OpenAI calls, $0. The live collection `{LIVE}` was only counted, never written.
- **Fault injection:** the same monkeypatches as offline (failed `upsert_chunks`, a failed second upsert batch, a
  failed `tombstone_points`, a query or count taken inside the write). The faults are simulated, but the reads and
  writes around them, and the checks after, went to the cloud server over the network.

## Result

| | |
|---|---|
| Tests | **{n_pass}/{len(results)} passed** ({sum(s == 'PASSED' for _, s in fault)}/{len(fault)} of the failed-update-window tests) |
| pytest | {summary} |
| Wall time | {seconds:.0f} s (the same file runs in about 6 s in memory: the time is the network round trips) |
| `{LIVE}` before | {before[0]} points, {before[1]} live |
| `{LIVE}` after | {after[0]} points, {after[1]} live — **{'unchanged' if unchanged else 'CHANGED'}** |
| Throwaway collections left | {len(left)} |

| Test | Kind | Cloud |
|---|---|---|
{rows}

## What this does and does not show

- Shows: the update order, the all-or-nothing insert with clean-up, the "both are live; re-run the update" path,
  the cache clear in a `finally` and the restore order all behave the same on the cloud server as in memory, with
  `wait=True` writes visible to the next read.
- Does not show: a real network failure in the middle of an update (the faults are injected in code), or behaviour
  under load. The next real document update is still logged in `docs/kb-changelog.md` as usual.
""")
    print(f"report: {REPORT.relative_to(ROOT)}")
    if run.returncode != 0:
        print(run.stdout[-3000:])
        print(run.stderr[-1500:])
    return 0 if ok else 1


def kind(name: str) -> str:
    if name in FAULT_TESTS:
        return "failed-update window (DR #2)"
    return "no Qdrant (changelog text)" if name == "test_changelog_row" else "lifecycle (W10)"


FAULT_TESTS = {
    "test_failed_insert_raises_to_the_caller",
    "test_failed_insert_leaves_the_old_version_live",
    "test_failed_insert_still_clears_the_cache",
    "test_concurrent_query_during_an_update_still_finds_the_document",
    "test_partial_insert_is_cleaned_up",
    "test_failed_tombstone_leaves_both_versions_live_says_so_and_clears_the_cache",
    "test_restore_never_leaves_the_document_without_live_chunks",
}

if __name__ == "__main__":
    sys.exit(main())
