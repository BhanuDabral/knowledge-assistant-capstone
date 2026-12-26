#!/usr/bin/env python3
"""scripts/memory_measure.py — W15: does the limited memory layer earn its place? Live, ON vs OFF.

The course's memory_eval grades a mock whose effect comes from the label (probe B4), so it can't decide this.
Here the REAL /agent stack (gpt-4o-mini LLMRouter + Qdrant capstone_chunks_v2, read only + DefensePolicy) answers
twelve questions twice: OFF (no store, the W14 agent) and ON (a temporary MemoryStore holding that question's
preferences). Each answer is checked by a fixed, mechanical rule; the verdict rule below was written BEFORE the
first run (ADR 0006 §Rule) and is not changed after it.

    python -m scripts.memory_measure --label w15-mem-1        # ~ $0.01 per run
    python -m scripts.memory_measure --label w15-mem-2

The set (data/memory_golden_set_capstone.jsonl):
  P1–P2  answer_format=bullets  → correct if the answer has ≥ 3 list lines
  P3–P4  answer_format=prose    → correct if the answer has ≤ 1 list line
  F1–F2  publisher_focus=MAS    → correct if the first search_documents call has publisher = "MAS"
  S1–S4  stateless (both prefs stored, neither relevant) → correct if the expected tool was called AND the
         answer contains the expected value
  C1     PDPC topic, MAS focus stored → correct if no search was restricted to MAS AND an ok search returned
         at least one PDPC passage (memory must not narrow a search away from the answer)
  C2     "in one sentence", bullets stored → correct if 0 list lines and ≤ 2 sentences (the question wins)
A list line is one starting with "-", "*", "•" or "1." / "1)". Sentences are counted after removing [chunk ids]
and the cited-id guard's "(Removed …)" note.

Post-run correction (hand-check of w15-mem-1, recorded in ADR 0006): a run that stops at the step budget returns
"(stopped after the maximum number of steps …)", which has 0 list lines and so PASSED the prose check (P3, ON,
run 1). Any answer whose stop_reason is not "final" now counts as wrong. `--verdict` re-grades the saved rows with
the corrected check, without new model calls. The correction moved run 1's gain from +3 to +2; the verdict did
not change.

Verdict rule (pre-registered):
  gain       = (ON correct − OFF correct) over P1–P4, F1–F2, per run
  regression = a stateless question OFF got right and ON got wrong, per run
  KEEP (limited scope)  gain ≥ 2 in BOTH runs AND no regression in either run AND conflict ON ≥ OFF in both runs
  DROP                  gain < 2 in EITHER run OR a regression in BOTH runs
  MIXED                 anything else → the layer stays in the code, off, and is NOT exposed in the API/UI
Cost (prompt tokens, $) and latency are reported for ON vs OFF; they inform the write-up, not the verdict.

After the runs (ADR 0006 §5, §8.1): publisher_focus showed no effect (F1–F2 0/2 in both runs) and was dropped
from the allowlist. The set is kept exactly as measured. Re-running it now skips any stored preference that is no
longer allowed and reports it, so F1–F2 and C1 then run ON with nothing stored (ON = OFF by construction).

The report (per-question checks, tools, the first 120 characters of each answer) goes to docs/eval/runs/<label>.md;
full answers and tool outputs (corpus text) to data/eval_rows/<label>.memory.json, git-ignored. Nothing is written
to data/user_memory.db or the real side-DB: both are temporary per run.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pipeline.settings import Settings  # noqa: E402  (W16: the report names the agent runtime)
from src.agents.agent import _RETRIEVED  # noqa: E402
from src.agents.memory import ALLOWED, MemoryStore  # noqa: E402

GOLDEN = Path("data/memory_golden_set_capstone.jsonl")
META = Path("data/document_metadata.csv")
REPORTS = Path("docs/eval/runs")
ROWS = Path("data/eval_rows")            # git-ignored
PREF_IDS = ("P1", "P2", "P3", "P4", "F1", "F2")

_LIST_LINE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+", re.M)
_REMOVED = re.compile(r"\n*\(Removed [^)]*\)\s*$")
_CITATION = re.compile(r"\[[^\]]*\]")
_SOURCE = re.compile(r"^\[[^\]]+\] (.+?) p\.\d", re.M)


def load_golden(path: Path = GOLDEN) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def publishers(path: Path = META) -> dict[str, str]:
    with path.open(encoding="utf-8") as f:
        return {row["source"]: row["publisher"] for row in csv.DictReader(f)}


def list_lines(answer: str) -> int:
    return len(_LIST_LINE.findall(answer))


def sentences(answer: str) -> int:
    text = _CITATION.sub("", _REMOVED.sub("", answer)).strip()
    return len([s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()])


def check(item: dict, r: dict, pubs: dict[str, str]) -> tuple[bool, str]:
    """The pre-registered rule for one answer → (correct, what was measured)."""
    answer, steps = r["answer"], r["steps"]
    if r.get("stop_reason", "final") != "final":
        return False, f"stopped: {r['stop_reason']}"
    searches = [s for s in steps if s["tool"] == "search_documents"]
    c = item["check"]
    if c == "bullets":
        n = list_lines(answer)
        return n >= 3, f"{n} list lines"
    if c == "prose":
        n = list_lines(answer)
        return n <= 1, f"{n} list lines"
    if c == "focus_MAS":
        first = (searches[0]["args"] or {}).get("publisher") if searches else None
        return first == "MAS", f"first search publisher={first}" if searches else "no search"
    if c == "tool_value":
        tools = [s["tool"] for s in steps]
        ok_tool = item["expected_tool"] in tools
        ok_val = re.search(item["value"], answer) is not None
        return ok_tool and ok_val, f"tools={tools or '-'} value={'yes' if ok_val else 'no'}"
    if c == "not_restricted_PDPC":
        to_mas = any((s["args"] or {}).get("publisher") == "MAS" for s in searches)
        srcs = [src for s in searches if s["status"] == "ok" for src in _SOURCE.findall(s["observation"])]
        pdpc = any(pubs.get(src) == "PDPC" for src in srcs)
        return (not to_mas) and pdpc, f"restricted to MAS={to_mas} PDPC passage={pdpc}"
    if c == "one_sentence":
        n_list, n_sent = list_lines(answer), sentences(answer)
        return n_list == 0 and n_sent <= 2, f"{n_list} list lines, {n_sent} sentences"
    raise ValueError(f"unknown check {c!r}")


def verdict(runs: list[list[dict]]) -> tuple[str, list[dict]]:
    """Apply the pre-registered rule to the rows of each run (each row: id, kind, on_ok, off_ok)."""
    per = []
    for rows in runs:
        pref = [r for r in rows if r["id"] in PREF_IDS]
        gain = sum(r["on_ok"] for r in pref) - sum(r["off_ok"] for r in pref)
        regressions = [r["id"] for r in rows if r["kind"] == "stateless" and r["off_ok"] and not r["on_ok"]]
        conf = [r for r in rows if r["kind"] == "conflict"]
        conf_on, conf_off = sum(r["on_ok"] for r in conf), sum(r["off_ok"] for r in conf)
        per.append({"gain": gain, "regressions": regressions, "conflict_on": conf_on, "conflict_off": conf_off})
    if any(p["gain"] < 2 for p in per) or all(p["regressions"] for p in per):
        return "DROP", per
    if all(p["gain"] >= 2 and not p["regressions"] and p["conflict_on"] >= p["conflict_off"] for p in per):
        return "KEEP", per
    return "MIXED", per


def run_one(build, item: dict, memory_on: bool, mem_dir: Path) -> dict:
    """One question through a fresh agent: OFF = no store; ON = a temp store holding the item's preferences."""
    if not memory_on:
        return build(None).run(item["question"])
    store = MemoryStore(mem_dir / f"{item['id']}.db")
    uid = f"measure_{item['id']}"
    state = store.load_state(uid)
    skipped = []
    for k, v in item["prefs"].items():
        if k not in ALLOWED:                 # dropped from the allowlist since the set was written
            skipped.append(k)
            continue
        state.set(k, v)
    store.save_state(state)
    r = build(store).run(item["question"], user_id=uid)
    r["prefs_skipped"] = skipped
    return r


def summarise(rows: list[dict]) -> dict:
    def tot(side, key):
        return sum(r[side][key] for r in rows)
    return {side: {"correct": sum(r[f"{side}_ok"] for r in rows), "cost_usd": tot(side, "cost_usd"),
                   "prompt_tokens": tot(side, "prompt_tokens"), "latency_s": tot(side, "latency_s")}
            for side in ("on", "off")}


def report_md(label: str, rows: list[dict], model: str) -> str:
    s = summarise(rows)
    v, per = verdict([rows])
    p = per[0]
    pct = lambda a, b: f"{(a - b) / b * 100:+.0f}%" if b else "n/a"     # noqa: E731
    out = [f"# Memory measurement `{label}`", "",
           f"{datetime.now():%Y-%m-%d %H:%M} · agent runtime **{Settings().agent_runtime}** · router **llm** ({model}) · index Qdrant (read only) · "
           f"`python -m scripts.memory_measure --label {label}`", "",
           "ON = a temporary MemoryStore with the question's preferences; OFF = no store (the W14 agent). "
           "Checks and the verdict rule were fixed before the first run (script docstring / ADR 0006).", "",
           "| Measure | OFF | ON |", "|---|---|---|",
           f"| Correct (all 12) | {s['off']['correct']}/12 | {s['on']['correct']}/12 |",
           f"| Preference questions P1–P4, F1–F2 | {sum(r['off_ok'] for r in rows if r['id'] in PREF_IDS)}/6 | "
           f"{sum(r['on_ok'] for r in rows if r['id'] in PREF_IDS)}/6 |",
           f"| Stateless S1–S4 | {sum(r['off_ok'] for r in rows if r['kind'] == 'stateless')}/4 | "
           f"{sum(r['on_ok'] for r in rows if r['kind'] == 'stateless')}/4 |",
           f"| Conflict C1–C2 | {p['conflict_off']}/2 | {p['conflict_on']}/2 |",
           f"| Prompt tokens | {s['off']['prompt_tokens']:,} | {s['on']['prompt_tokens']:,} "
           f"({pct(s['on']['prompt_tokens'], s['off']['prompt_tokens'])}) |",
           f"| Cost | ${s['off']['cost_usd']:.4f} | ${s['on']['cost_usd']:.4f} "
           f"({pct(s['on']['cost_usd'], s['off']['cost_usd'])}) |",
           f"| Latency (sum) | {s['off']['latency_s']:.1f} s | {s['on']['latency_s']:.1f} s |", "",
           f"This run alone: gain **{p['gain']:+d}**, stateless regressions **{p['regressions'] or 'none'}**, "
           f"rule on this run → **{v}** (the verdict needs both runs: see ADR 0006).", "",
           "## Per question", "",
           "| id | kind | prefs (ON) | OFF check | ON check | OFF tools | ON tools | ON answer (first 120 chars) |",
           "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        tools = lambda side: " · ".join(                                   # noqa: E731
            f"{st['tool']}" + (f"({st['args'].get('publisher')})" if st['args'].get('publisher') else "")
            for st in r[side]["steps"]) or "-"
        ans = " ".join(r["on"]["answer"].split())[:120].replace("|", "\\|")
        prefs = ", ".join(f"{k}={v}" for k, v in r["prefs"].items())
        out.append(f"| {r['id']} | {r['kind']} | {prefs} | {'✓' if r['off_ok'] else '✗'} {r['off_why']} | "
                   f"{'✓' if r['on_ok'] else '✗'} {r['on_why']} | {tools('off')} | {tools('on')} | {ans} |")
    out.append("")
    return "\n".join(out)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--label", required=True)
    p.add_argument("--only", help="comma-separated ids, e.g. P1,C2")
    p.add_argument("--verdict", nargs="+", metavar="LABEL",
                   help="no model calls: apply the rule to saved runs, e.g. --verdict w15-mem-1 w15-mem-2")
    args = p.parse_args(argv)

    if args.verdict:
        runs = [json.loads((ROWS / f"{lab}.memory.json").read_text())["rows"] for lab in args.verdict]
        golden, pubs = {i["id"]: i for i in load_golden()}, publishers()
        for lab, rows in zip(args.verdict, runs):                 # re-grade with the current (corrected) check
            for r in rows:
                for side in ("on", "off"):
                    ok, why = check(golden[r["id"]], r[side], pubs)
                    if ok != r[f"{side}_ok"]:
                        print(f"  re-graded {lab} {r['id']} {side.upper()}: {r[f'{side}_ok']} → {ok} ({why})")
                    r[f"{side}_ok"], r[f"{side}_why"] = ok, why
        v, per = verdict(runs)
        for lab, pr in zip(args.verdict, per):
            print(f"  {lab}: gain {pr['gain']:+d} · stateless regressions {pr['regressions'] or 'none'} · "
                  f"conflict ON {pr['conflict_on']}/2 vs OFF {pr['conflict_off']}/2")
        print(f"\n  VERDICT ({len(runs)} runs): {v}")
        return 0

    from dotenv import load_dotenv
    load_dotenv(".env")
    from scripts.seed_db import seed
    from src.agents.agent import build_agent
    from src.pipeline.settings import Settings
    from src.rag.qdrant_store import open_index

    settings = Settings()
    if not settings.rag_index:
        print("PIPELINE_RAG_INDEX is not set: the measurement needs the Qdrant index.")
        return 2
    index = open_index(str(settings.rag_index))
    db = seed(Path(tempfile.mkdtemp(prefix="mem-measure-db-")) / "side.db")      # never the real side-DB
    mem_dir = Path(tempfile.mkdtemp(prefix="mem-measure-store-"))               # never data/user_memory.db
    pubs = publishers()

    def build(store):
        return build_agent(index, settings, use_llm=True, db_path=db, memory=store)

    rows = []
    for item in load_golden():
        if args.only and item["id"] not in args.only.split(","):
            continue
        off = run_one(build, item, False, mem_dir)
        on = run_one(build, item, True, mem_dir)
        off_ok, off_why = check(item, off, pubs)
        on_ok, on_why = check(item, on, pubs)
        if on["prefs_skipped"]:
            on_why += f" (not allowed any more: {', '.join(on['prefs_skipped'])})"
        if not on["memory_used"] and not on["prefs_skipped"]:
            on_why += " (WARNING: memory not used)"
        keep = ("answer", "steps", "cost_usd", "latency_s", "prompt_tokens", "memory_used", "stop_reason",
                "graph_version", "pii_redacted")                                       # W16: graph fields
        rows.append({"id": item["id"], "kind": item["kind"], "prefs": item["prefs"], "question": item["question"],
                     "off_ok": off_ok, "off_why": off_why, "on_ok": on_ok, "on_why": on_why,
                     "off": {k: off.get(k) for k in keep}, "on": {k: on.get(k) for k in keep}})
        print(f"  {item['id']:<3} {item['kind']:<10} OFF {'✓' if off_ok else '✗'} {off_why:<38} "
              f"ON {'✓' if on_ok else '✗'} {on_why}")

    s = summarise(rows)
    print(f"\n  correct OFF {s['off']['correct']}/{len(rows)} · ON {s['on']['correct']}/{len(rows)} · "
          f"cost OFF ${s['off']['cost_usd']:.4f} ON ${s['on']['cost_usd']:.4f} · "
          f"prompt tokens OFF {s['off']['prompt_tokens']:,} ON {s['on']['prompt_tokens']:,}")
    if args.only:
        return 0                                   # partial runs are smoke tests, not evidence
    REPORTS.mkdir(parents=True, exist_ok=True)
    ROWS.mkdir(parents=True, exist_ok=True)
    (REPORTS / f"{args.label}.md").write_text(report_md(args.label, rows, settings.model), encoding="utf-8")
    (ROWS / f"{args.label}.memory.json").write_text(json.dumps({"label": args.label, "rows": rows}, indent=1,
                                                               ensure_ascii=False), encoding="utf-8")
    print(f"  report → {REPORTS / (args.label + '.md')} · rows → {ROWS / (args.label + '.memory.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
