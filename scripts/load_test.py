"""scripts/load_test.py — W22 (M4): run Locust against the capstone's /ask, at one or more user counts.

    python -m scripts.load_test --mode live --users 5 --seconds 60 --label live-5u          # the lab's required run
    python -m scripts.load_test --mode live --users 5 --seconds 60 --cache on --label live-5u-cache
    python -m scripts.load_test --mode stub --users 5,20,50,200 --seconds 20 --label stub   # $0, no API key used

For each user count it starts a fresh API on its own port, runs locustfile.py, and stops the API again. Nothing of
yours is touched: the cache is a temporary file, and /ask writes to no database.

  live  the real OpenAI and Qdrant Cloud, from .env. Costs about $0.00018 per request.
  stub  the same API code against scripts/load_stub.py (local stand-ins with the measured latencies). $0.

--max-usd (default 0.10) is checked before each step, using the spend so far plus an estimate for the next one.
Cost is read from the API's own log (real token usage); query embeddings (~$0.0000003 each) are not in it.
Locust is looked up in $LOCUST_BIN, then ../.venvs/loadtest/bin/locust, then PATH (requirements-load.txt).
Results: docs/wk22-load-runs/<label>.json, numbers only.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "wk22-load-runs"
API_PORT, STUB_PORT = 8010, 8011                      # not 8000: your own API can keep running
USD_PER_REQUEST = 0.00018                             # measured live, 2026-12-29
SECONDS_PER_CYCLE = 6.0                               # ~4 s answer + 1-3 s reading
_COST = re.compile(r"stream done .*cost_usd=([\d.]+)")


def find_locust() -> str:
    beside = ROOT.parent / ".venvs" / "loadtest" / "bin" / "locust"
    found = os.environ.get("LOCUST_BIN") or (str(beside) if beside.exists() else shutil.which("locust"))
    if not found:
        sys.exit("Locust not found. Install it in its own venv (see requirements-load.txt) or set LOCUST_BIN.")
    return found


def estimate_usd(users: int, seconds: int, mode: str, cache: str) -> float:
    if mode == "stub":
        return 0.0
    requests = users * seconds / SECONDS_PER_CYCLE + users
    return round((min(requests, 5 * users) if cache == "on" else requests) * USD_PER_REQUEST, 4)


def api_env(mode: str, cache: str, tmp: Path) -> dict:
    env = {**os.environ, "PIPELINE_CACHE": cache, "PIPELINE_CACHE_DB": str(tmp / "cache.db"), "PIPELINE_USE_FAKE": "0"}
    if mode == "stub":                                # a variable that is set wins over .env, so no key is sent
        base = f"http://127.0.0.1:{STUB_PORT}"
        env.update(OPENAI_BASE_URL=base + "/v1", OPENAI_API_KEY="stub", QDRANT_URL=base, QDRANT_API_KEY="",
                   PIPELINE_RAG_INDEX="qdrant:stub", PIPELINE_RETRIEVAL="dense")
    return env


def wait_for(url: str, proc: subprocess.Popen, seconds: float = 60) -> None:
    end = time.time() + seconds
    while time.time() < end:
        if proc.poll() is not None:
            raise RuntimeError(f"the server stopped at start-up (exit {proc.returncode}); is the port in use?")
        try:
            urllib.request.urlopen(url, timeout=2)
            return
        except OSError:
            time.sleep(0.3)
    raise RuntimeError(f"{url} did not answer within {seconds:.0f} s")


def parse_stats(path: Path) -> dict:
    """Locust's <prefix>_stats.csv → our numbers. Locust rounds percentiles to 2 significant digits."""
    rows = {r["Name"]: r for r in csv.DictReader(path.open(encoding="utf-8"))}
    ask, ttft = rows.get("/ask"), rows.get("first token")
    if ask is None:
        raise ValueError(f"no /ask row in {path}: no request finished")
    n, bad = int(ask["Request Count"]), int(ask["Failure Count"])

    def sec(row, col):
        return round(float(row[col]) / 1000, 2)
    return {"requests": n, "failures": bad, "error_pct": round(100 * bad / n, 1) if n else None,
            "rps": round(float(ask["Requests/s"]), 2), "p50_s": sec(ask, "50%"), "p95_s": sec(ask, "95%"),
            "p99_s": sec(ask, "99%"), "max_s": sec(ask, "100%"),
            "ttft_p50_s": sec(ttft, "50%") if ttft else None, "ttft_p95_s": sec(ttft, "95%") if ttft else None}


def parse_failures(path: Path) -> dict[str, int]:
    if not path.exists():
        return {}
    out: dict[str, int] = {}
    for r in csv.DictReader(path.open(encoding="utf-8")):
        out[r["Error"][:160]] = out.get(r["Error"][:160], 0) + int(r["Occurrences"])
    return out


def cost_in(log_text: str) -> tuple[float, int]:
    costs = [float(c) for c in _COST.findall(log_text)]
    return round(sum(costs), 6), len(costs)


def knee(steps: list[dict]) -> int | None:
    """Rule L2: the first step with errors above 1%, or p95 above 2x the first step's."""
    return next((s["users"] for s in steps if s["error_pct"] > 1 or s["p95_s"] > 2 * steps[0]["p95_s"]), None)


def run_step(users: int, seconds: int, mode: str, cache: str, locust: str, html: Path | None) -> dict:
    procs: list[subprocess.Popen] = []
    with tempfile.TemporaryDirectory(prefix="loadtest-") as d:
        tmp = Path(d)
        log = (tmp / "api.log").open("w", encoding="utf-8")
        try:
            if mode == "stub":
                procs.append(subprocess.Popen(
                    [sys.executable, "-m", "uvicorn", "scripts.load_stub:app", "--port", str(STUB_PORT), "--workers", "3",
                     "--log-level", "warning"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
                wait_for(f"http://127.0.0.1:{STUB_PORT}/", procs[-1])
            procs.append(subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "api.main:app", "--port", str(API_PORT)], cwd=ROOT,
                env=api_env(mode, cache, tmp), stdout=log, stderr=subprocess.STDOUT))
            wait_for(f"http://127.0.0.1:{API_PORT}/health", procs[-1])
            cmd = [locust, "-f", str(ROOT / "locustfile.py"), "--headless", "--users", str(users), "--spawn-rate",
                   str(max(1, users // 4)), "--run-time", f"{seconds}s", "--stop-timeout", "45", "--only-summary",
                   "--host", f"http://127.0.0.1:{API_PORT}", "--csv", str(tmp / "r")]
            if html:
                cmd += ["--html", str(html)]
            r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=seconds + 120)
            if not (tmp / "r_stats.csv").exists():
                raise RuntimeError("Locust wrote no results:\n" + r.stderr[-800:])
            out = {"users": users, "seconds": seconds, **parse_stats(tmp / "r_stats.csv"),
                   "errors": parse_failures(tmp / "r_failures.csv")}
        finally:
            for p in reversed(procs):                 # only the processes started here
                p.terminate()
            for p in procs:
                try:
                    p.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    p.kill()
            log.close()
        text = (tmp / "api.log").read_text(encoding="utf-8", errors="replace")
        usd, priced = cost_in(text)
        out.update(cost_usd=usd if mode == "live" else 0.0,
                   cost_per_request=round(usd / priced, 6) if priced and mode == "live" else 0.0,
                   cache_hits=text.count("cache hit (stream)"), rate_limited=text.count("429 Too Many Requests"),
                   api_errors=text.count("Exception in ASGI application"))
        return out


def table(steps: list[dict]) -> str:
    lines = ["  users   req    rps    p50    p95    p99   first token p50   error %   429s   cost $"]
    for s in steps:
        lines.append(f"  {s['users']:>5} {s['requests']:>5} {s['rps']:>6.2f} {s['p50_s']:>6.2f} {s['p95_s']:>6.2f} "
                     f"{s['p99_s']:>6.2f} {s['ttft_p50_s'] or 0:>17.2f} {s['error_pct']:>9.1f} {s['rate_limited']:>6} "
                     f"{s['cost_usd']:>8.4f}")
    return "\n".join(lines)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--mode", choices=("live", "stub"), required=True)
    p.add_argument("--users", default="5", help="one count, or several: 5,20,50")
    p.add_argument("--seconds", type=int, default=60)
    p.add_argument("--cache", choices=("on", "off"), default="off")
    p.add_argument("--label", help="save docs/wk22-load-runs/<label>.json")
    p.add_argument("--max-usd", type=float, default=0.10)
    p.add_argument("--html", type=Path, help="folder for Locust's HTML reports")
    args = p.parse_args(argv)
    locust, steps, spent = find_locust(), [], 0.0
    for users in (int(u) for u in args.users.split(",")):
        need = estimate_usd(users, args.seconds, args.mode, args.cache)
        if spent + need > args.max_usd:
            print(f"  stopped before {users} users: ${spent:.4f} spent + ~${need:.4f} would pass --max-usd {args.max_usd}")
            break
        html = args.html / f"{args.label or args.mode}-{users}u.html" if args.html else None
        steps.append(run_step(users, args.seconds, args.mode, args.cache, locust, html))
        spent += steps[-1]["cost_usd"]
        print(table(steps[-1:]) if len(steps) == 1 else table(steps[-1:]).split("\n")[1], flush=True)
        for err, k in steps[-1]["errors"].items():
            print(f"          {k} x {err}")
    if not steps:
        return 1
    k = knee(steps)
    print(f"\n  knee (rule L2): {f'{k} users' if k else 'not reached'} · spent ${spent:.4f}")
    if args.label:
        OUT.mkdir(parents=True, exist_ok=True)
        path = OUT / f"{args.label}.json"
        path.write_text(json.dumps({"label": args.label, "when": f"{datetime.now():%Y-%m-%d %H:%M}", "mode": args.mode,
                                    "cache": args.cache, "knee_users": k, "spent_usd": round(spent, 4),
                                    "steps": steps}, indent=1) + "\n", encoding="utf-8")
        print(f"  saved {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
