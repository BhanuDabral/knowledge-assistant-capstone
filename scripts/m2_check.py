#!/usr/bin/env python3
"""scripts/m2_check.py — W12: is the M2 deliverable in shape? (the course's checker, on the capstone repo)

    python scripts/m2_check.py              # documents (items 3-5) + the debugging docs; offline, $0
    python scripts/m2_check.py --run-eval   # also item 2: run `pytest eval -q` (offline, $0)
    python scripts/m2_check.py --api http://localhost:8000   # also item 1: /health + one /ask_batched (~$0.0002)

M2 has five items: 1 the production API, 2 the eval suite, 3 the 8-KPI snapshot, 4 ADR v2 (M2), 5 the DR #2
one-pager. Exit code 0 = every check run passed.

Capstone changes from the course's version, and why:
  • The DR #2 one-pager is found as docs/dr/dr2-summary*.md. The course's checker only read
    dr2-summary-EXAMPLE.md or dr2-summary-template.md, so a real one-pager (dr2-summary.md) failed its own check.
  • Paths resolve from the repo (this file's parent), not the current directory.
  • One more document check: the KPI #4 reconciliation is written down (the milestone's "honesty moment").
  • Items 1-2 can be checked, not just printed (--api, --run-eval).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GREEN, RED, YEL, NC = "\033[32m", "\033[31m", "\033[33m", "\033[0m"


def _read(rel: str) -> str:
    p = ROOT / rel
    return p.read_text(encoding="utf-8") if p.exists() else ""


def check(label: str, ok: bool, hint: str = "") -> bool:
    print(f"  {GREEN + '✓' + NC if ok else RED + '✗' + NC} {label}" + (f"  — {hint}" if not ok and hint else ""))
    return ok


def documents() -> bool:
    print("M2 deliverable — document checks (items 3–5):\n")
    ok = True
    snap = _read("docs/kpi/wk12-snapshot.md")
    ok &= check("KPI snapshot: docs/kpi/wk12-snapshot.md exists", bool(snap), "write the 8-KPI dashboard")
    ok &= check("KPI snapshot: all 8 KPI rows present",
                all(re.search(rf"^\|\s*{n}\s*\|", snap, re.M) for n in range(1, 9)))
    ok &= check("KPI snapshot: wk6→wk12 trajectory + commentary",
                "trajectory" in snap.lower() and "commentary" in snap.lower())
    ok &= check("KPI snapshot: KPI #4 reconciliation documented", "reconcil" in snap.lower())
    adr = _read("docs/adr/0001-capstone-framing.md")
    ok &= check("ADR: docs/adr/0001-capstone-framing.md exists", bool(adr))
    ok &= check("ADR: marked v2 (M2)", "v2 (m2)" in adr.lower())
    ok &= check("ADR: consolidates Phase 2 (retrieval + lifecycle + eval)",
                all(k in adr.lower() for k in ("rerank", "tombstone", "ragas")))
    drs = sorted((ROOT / "docs" / "dr").glob("dr2-summary*.md"))
    dr = drs[0].read_text(encoding="utf-8") if drs else ""
    ok &= check(f"DR #2 one-pager: docs/dr/dr2-summary*.md exists{' (' + drs[0].name + ')' if drs else ''}", bool(dr))
    ok &= check("DR #2 one-pager: covers retrieval + KB lifecycle + KPIs",
                all(k in dr.lower() for k in ("retriev", "lifecycle", "kpi")))
    ok &= check("Debugging runbook present (docs/runbooks/rag_debugging.md)", bool(_read("docs/runbooks/rag_debugging.md")))
    ok &= check("Failure taxonomy present (docs/debugging/rag_failure_taxonomy.md)",
                bool(_read("docs/debugging/rag_failure_taxonomy.md")))
    return ok


def eval_suite() -> bool:
    print("\nItem 2 — eval suite (pytest eval -q):")
    r = subprocess.run([sys.executable, "-m", "pytest", "eval", "-q", "-p", "no:cacheprovider"],
                       cwd=ROOT, capture_output=True, text=True)
    last = [line for line in r.stdout.splitlines() if line.strip()][-1] if r.stdout.strip() else r.stderr[-200:]
    return check(f"pytest eval: {last.strip('= ')}", r.returncode == 0)


def api(base: str) -> bool:
    print(f"\nItem 1 — production API at {base}:")
    try:
        with urllib.request.urlopen(f"{base}/health", timeout=10) as resp:
            health = json.load(resp)
        ok = check(f"GET /health → {health}", health == {"status": "ok"})
        req = urllib.request.Request(f"{base}/ask_batched", data=json.dumps(
            {"question": "What are the four FEAT principles?"}).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=90) as resp:
            ans = json.load(resp)
        ok &= check(f"POST /ask_batched → schema {ans.get('schema_version')}, {len(ans.get('sources', []))} sources, "
                    f"${ans.get('cost_usd', 0):.6f}", bool(ans.get("content")))
        return ok
    except Exception as exc:
        return check("API reachable", False, f"{type(exc).__name__}: start it with `uvicorn api.main:app --port 8000`")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--run-eval", action="store_true", help="also run item 2 (pytest eval -q)")
    p.add_argument("--api", metavar="URL", help="also check item 1 against a running API, e.g. http://localhost:8000")
    args = p.parse_args(argv)
    ok = documents()
    if args.run_eval:
        ok &= eval_suite()
    if args.api:
        ok &= api(args.api.rstrip("/"))
    if not (args.run_eval and args.api):
        print(f"\n{YEL}Items 1–2 not checked in this run{NC}: add --run-eval and --api http://localhost:8000 "
              f"(start the API: uvicorn api.main:app --port 8000).")
    print(f"\n{GREEN + 'M2 checks passed.' + NC if ok else RED + 'Some M2 checks failed (see ✗ above).' + NC}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
