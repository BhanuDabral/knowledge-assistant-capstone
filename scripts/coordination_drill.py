#!/usr/bin/env python3
"""scripts/coordination_drill.py — W21: inject → observe → fix → verify, on the capstone's tool chain.

One agent (W19 single-agent path), so the coordination failures are tool-to-tool. Each scenario runs twice on the
same inputs: BEFORE (the W21 defense off, i.e. the W20 code path) and AFTER (the shipped default), and checks the
after-run is blocked or bounded. Offline and deterministic: ScriptedRouter, a stub search tool, a synthetic
12-chunk index, temp SQLite files, a fake clock. $0.

    python -m scripts.coordination_drill list
    python -m scripts.coordination_drill run C1 L1            # print the before/after traces
    python -m scripts.coordination_drill run-all --save docs/wk21-failure-runs

    D1  deadlock (a): a tool call that hangs                  → per-attempt timeout + abort (M3, tested only)
    D2  deadlock (b): an approval nobody decides              → approval lease: expire, audit, refuse late approve
    C1  cascade: context read on a chunk id no search returned → provenance check before the hand-off
    L1  circular: the router asks for the same call forever   → repeat-call breaker + graceful step limit
    P2  stretch: two requests escalate the same question      → DB write lock (BEGIN IMMEDIATE) on the dedupe

Traces hold synthetic text only (no corpus passages), so docs/wk21-failure-runs/ is safe to commit.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from src.agents.agent import Agent  # noqa: E402
from src.agents.approvals import ApprovalLog  # noqa: E402
from src.agents.better_tools import EscalationLog, GetPassageContextTool  # noqa: E402
from src.agents.coordination import APPROVAL_LEASE_S, LeaseExpired  # noqa: E402
from src.agents.defenses import DefensePolicy  # noqa: E402
from src.agents.graph import GraphAgent  # noqa: E402
from src.agents.injection import InjectionDefense  # noqa: E402
from src.agents.router import Decision, ScriptedRouter  # noqa: E402
from src.agents.toolkit import CalculateTool, SendAnswerEmailTool  # noqa: E402
from src.agents.toolkit.base import Tool  # noqa: E402
from src.rag.naive_rag import RagIndex  # noqa: E402

DOC = "Test Guide.pdf"


class _SearchArgs(BaseModel):
    query: str
    k: int = 4


class StubSearch(Tool):
    """search_documents stand-in over the synthetic guide (two fixed passages)."""
    name, description, Args, untrusted_output = "search_documents", "Search the documents.", _SearchArgs, True
    delay_s = 0.0                                   # D1 sets a hang

    def run(self, query: str, k: int = 4) -> str:
        if self.delay_s:
            time.sleep(self.delay_s)
        return (f"search_documents: 2 passages for '{query}'\n"
                "[test-guide:p2:c5] Test Guide.pdf p.2: chunk 5 of the guide. The four conditions are:\n"
                "[test-guide:p1:c1] Test Guide.pdf p.1: chunk 1 of the guide.")


def _index() -> RagIndex:
    chunks = [{"chunk_id": f"test-guide:p{1 + i // 3}:c{i}", "source": DOC, "page_start": 1 + i // 3,
               "page_end": 1 + i // 3, "section_path": "Guide", "text": f"chunk {i} of the guide."} for i in range(12)]
    return RagIndex(np.zeros((len(chunks), 4), dtype=np.float32), chunks, {"documents": [DOC]})


def _steps(r: dict) -> list[dict]:
    return [{k: s.get(k) for k in ("tool", "args", "status", "defense", "observation")} for s in r.get("steps", [])]


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self) -> float:
        return self.t


# ─── scenarios: each returns {"before": {...}, "after": {...}, "blocked": bool, "check": str} ───────────────
def d1_hung_tool(tmp: Path) -> dict:
    """A search that hangs. Before: the bare loop (no DefensePolicy) waits for it (1.5 s here stands in for
    'never returns'). After: the shipped policy, with a 0.25 s per-attempt limit for the drill (production: 20 s)."""
    def run(policy):
        search = StubSearch()
        search.delay_s = 1.5
        def decide(q, tools, history):                              # answers from what the tool returned
            last = next((h["content"] for h in reversed(history) if h.get("role") == "tool"), None)
            if last is None:
                return Decision.call("search_documents", query="conditions")
            if "failed" in last or "unavailable" in last:
                return Decision.answer("I could not search the documents just now; please try again.")
            return Decision.answer("The guide lists four conditions [test-guide:p2:c5].")
        router = ScriptedRouter(fn=decide)
        t0 = time.perf_counter()
        r = Agent([search], router, policy=policy).run("What are the four conditions?")
        return {"answer": r["answer"], "steps": _steps(r), "elapsed_s": round(time.perf_counter() - t0, 2)}
    before = run(None)
    after = run(DefensePolicy(timeout_s=0.25, sleep=lambda _: None))
    ok = after["steps"][0]["status"] == "degraded" and after["elapsed_s"] < before["elapsed_s"]
    return {"before": before, "after": after, "blocked": ok,
            "check": "after: the call is abandoned after 3 × 0.25 s attempts (degraded) and the run still answers"}


def d2_undecided_approval(tmp: Path) -> dict:
    """send_answer_email pauses for a person who never decides. Before: lease_s=None (W17-W20). After: 15 min."""
    send = Decision.call("send_answer_email", to="compliance-team", subject="FEAT summary",
                         body="Fairness, ethics, accountability, transparency.")

    def run(lease_s, wait_s, name):
        clock = Clock()
        outbox, log = SendAnswerEmailTool(tmp / f"{name}-outbox.db"), ApprovalLog(tmp / f"{name}-approvals.db")
        a = GraphAgent([outbox, CalculateTool()], ScriptedRouter([send, Decision.answer("sent")]),
                       policy=DefensePolicy(sleep=lambda _: None), pii_mode="regex", approvals=log,
                       approval_lease_s=lease_s, clock=clock)
        tid = a.run("Email the FEAT summary to the compliance team.", user_id="asha")["thread_id"]
        clock.t += wait_s
        waiting = a.pending()
        try:
            a.resume(tid, "approve", "lead-1")
            late = "approved late: the email WAS sent"
        except LeaseExpired:
            late = "refused: LeaseExpired (API 410), nothing sent"
        waited = f"{wait_s / 86400:g} days" if wait_s >= 86400 else f"{wait_s // 60:g} min {wait_s % 60:g} s"
        return {"waited": waited, "still_waiting": tid in waiting,
                "expires_in_s": waiting.get(tid, {}).get("expires_in_s"),
                "audit": [{k: row[k] for k in ("decision", "decided_by", "tool_name")} for row in log.rows()],
                "late_approve": late, "outbox": len(outbox.outbox())}
    before = run(None, 30 * 24 * 3600, "before")
    after = run(APPROVAL_LEASE_S, APPROVAL_LEASE_S + 1, "after")
    ok = (not after["still_waiting"] and after["outbox"] == 0 and after["audit"]
          and after["audit"][0]["decision"] == "expired")
    return {"before": before, "after": after, "blocked": ok,
            "check": "after: the lease voids the wait, an 'expired' audit row is written, a late Approve sends nothing"}


def c1_cascade(tmp: Path) -> dict:
    """The router hands get_passage_context a chunk id that no search returned (invented, or planted by a web page)."""
    script = [Decision.call("search_documents", query="conditions"),
              Decision.call("get_passage_context", chunk_id="test-guide:p4:c9"),
              Decision.answer("The fourth condition is in [test-guide:p4:c9].")]

    def run(checks):
        tools = [StubSearch(), GetPassageContextTool(_index(), db_path=tmp / "no-side.db")]
        r = GraphAgent(tools, ScriptedRouter(list(script)), policy=DefensePolicy(sleep=lambda _: None),
                       pii_mode="regex", planner="off", injection=InjectionDefense(),
                       approvals=ApprovalLog(tmp / "c1.db"), coordination_checks=checks).run("Four conditions?")
        return {"answer": r["answer"], "steps": _steps(r), "dropped_citations": r["dropped_citations"]}
    before, after = run(False), run(True)
    ok = after["steps"][1]["defense"] == "provenance" and after["dropped_citations"] == ["test-guide:p4:c9"]
    return {"before": before, "after": after, "blocked": ok,
            "check": "after: the hand-off is refused and the citation it would have produced is dropped"}


def l1_circular(tmp: Path) -> dict:
    """A router that keeps asking for the same search (W20: g014 and g017 looped to the step budget)."""
    def run(checks):
        router = ScriptedRouter(fn=lambda q, t, h: Decision.call("search_documents", query="conditions"))
        r = GraphAgent([StubSearch()], router, policy=DefensePolicy(sleep=lambda _: None), pii_mode="regex",
                       planner="off", approvals=ApprovalLog(tmp / "l1.db"), coordination_checks=checks).run("q?")
        return {"answer": r["answer"], "stop_reason": r["stop_reason"], "steps": _steps(r),
                "executed": sum(s["status"] == "ok" for s in r["steps"])}
    before, after = run(False), run(True)
    ok = after["executed"] == 1 and "Partial answer" in after["answer"]
    return {"before": before, "after": after, "blocked": ok,
            "check": "after: 1 call runs, the 3 repeats are refused, and the stop answers from what was gathered"}


def p2_escalation_race(tmp: Path) -> dict:
    """Two requests escalate the same question at the same moment; a 0.2 s pause widens the check→insert gap."""
    def run(lock, name):
        log = EscalationLog(tmp / f"{name}-esc.db", lock=lock)
        real = log._find_open

        def slow(con, k):
            row = real(con, k)
            time.sleep(0.2)
            return row
        log._find_open = slow
        barrier, results = threading.Barrier(2), []

        def go():
            barrier.wait()
            results.append(log.open_ticket("Is our breach notifiable?", "needs_legal_advice",
                                           "Asked for legal advice on a data breach."))
        ts = [threading.Thread(target=go) for _ in range(2)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        return {"tickets": len(log.rows()), "calls": sorted(results)}
    before, after = run(False, "before"), run(True, "after")
    return {"before": before, "after": after, "blocked": after["tickets"] == 1,
            "check": "after: the second request waits for the write lock, then reuses the first ticket"}


SCENARIOS = {
    "D1": ("deadlock (a): a hung tool call", "per-attempt timeout + abort (M3; tested, not new)", d1_hung_tool),
    "D2": ("deadlock (b): an approval nobody decides", "approval lease (W21 primitive)", d2_undecided_approval),
    "C1": ("cascade: context on a never-searched chunk id", "provenance check (W21)", c1_cascade),
    "L1": ("circular: the same call requested forever", "repeat-call breaker + graceful step limit (W21)", l1_circular),
    "P2": ("stretch: two simultaneous escalations", "DB write lock on the dedupe (W21 stretch)", p2_escalation_race),
}


def run_one(sid: str, tmp: Path) -> dict:
    failure, defense, fn = SCENARIOS[sid]
    out = fn(tmp)
    return {"scenario": sid, "failure": failure, "defense": defense, **out}


def _index_md(results: list[dict]) -> str:
    lines = ["# W21 failure runs — inject → observe → fix → verify\n\n",
             "Generated by `python -m scripts.coordination_drill run-all --save docs/wk21-failure-runs` (offline, $0). "
             "Each scenario ran twice on the same inputs: **before** = the W21 defense off (the W20 code path), "
             "**after** = the shipped default. Full traces are in the JSON files next to this page.\n\n",
             "| # | Failure injected | Defense | Before | After | Blocked |\n|---|---|---|---|---|---|\n"]
    for r in results:
        b, a = r["before"], r["after"]
        if r["scenario"] == "D1":
            bs, as_ = f"waited {b['elapsed_s']} s for the hang", f"abandoned after {a['elapsed_s']} s, run answered"
        elif r["scenario"] == "D2":
            bs = f"still waiting after {b['waited']}; late approve: {b['late_approve']}"
            as_ = f"expired after {a['waited']}; audit `{a['audit'][0]['decision']}`; {a['late_approve']}"
        elif r["scenario"] == "C1":
            bs = f"context read ran; citation kept (dropped: {b['dropped_citations'] or 'none'})"
            as_ = f"blocked by `{a['steps'][1]['defense']}`; dropped {a['dropped_citations']}"
        elif r["scenario"] == "L1":
            bs = f"{b['executed']} identical calls ran; `{b['stop_reason']}` with no answer"
            as_ = f"{a['executed']} call ran, {len(a['steps']) - a['executed']} refused; partial answer"
        else:
            bs, as_ = f"{b['tickets']} tickets for one question", f"{a['tickets']} ticket, reused"
        lines.append(f"| {r['scenario']} | {r['failure']} | {r['defense']} | {bs} | {as_} | "
                     f"{'✓' if r['blocked'] else '✗'} |\n")
    n = sum(r["blocked"] for r in results)
    lines.append(f"\n**{n}/{len(results)} blocked or bounded.** D1's 1.5 s hang stands in for a call that never "
                 "returns (the bare loop would wait forever). Whether the checks fire on normal questions is measured "
                 "live in `docs/kpi/wk21-snapshot.md`.\n")
    return "".join(lines)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    r = sub.add_parser("run")
    r.add_argument("ids", nargs="+", choices=list(SCENARIOS))
    ra = sub.add_parser("run-all")
    ra.add_argument("--save", type=Path)
    args = p.parse_args(argv)
    if args.cmd == "list":
        for sid, (failure, defense, _) in SCENARIOS.items():
            print(f"{sid}  {failure:48} → {defense}")
        return 0
    ids = args.ids if args.cmd == "run" else list(SCENARIOS)
    with tempfile.TemporaryDirectory() as d:
        results = [run_one(sid, Path(d)) for sid in ids]
    for res in results:
        print(f"\n══ {res['scenario']} · {res['failure']} → {res['defense']}")
        for arm in ("before", "after"):
            print(f"  {arm.upper()}: " + json.dumps(res[arm], ensure_ascii=False)[:600])
        print(f"  {'BLOCKED ✓' if res['blocked'] else 'NOT BLOCKED ✗'} — {res['check']}")
    n = sum(r["blocked"] for r in results)
    print(f"\n{n}/{len(results)} blocked or bounded")
    if args.cmd == "run-all" and args.save:
        args.save.mkdir(parents=True, exist_ok=True)
        for res in results:
            (args.save / f"{res['scenario']}.json").write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n",
                                                               encoding="utf-8")
        (args.save / "README.md").write_text(_index_md(results), encoding="utf-8")
        print(f"saved {len(results)} traces + README.md → {args.save}")
    return 0 if n == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
