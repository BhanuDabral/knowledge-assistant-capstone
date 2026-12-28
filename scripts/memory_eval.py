#!/usr/bin/env python3
"""scripts/memory_eval.py — W15: the memory-honesty drill (the course's activity), on the capstone agent.

    python3 scripts/memory_eval.py list              # the nine questions (no labels)
    python3 scripts/memory_eval.py run Q1            # one question, memory ON and OFF, with answers
    python3 scripts/memory_eval.py grade Q1 helps    # check your classification
    python3 scripts/memory_eval.py compare           # the full ON/OFF table + the verdict
    python3 scripts/memory_eval.py verdict           # the verdict line only
    python3 scripts/memory_eval.py answers           # the key (after you've graded)

The course's nine questions (data/memory_golden_set.jsonl: HR/IT/Finance examples, not our corpus) run through
our Agent with the course's memory-aware mock, so the result is the course's: helped 2, hurt 2, neutral 5.

Two things differ from the course:
  * B1 fixed: every run uses a temporary memory database. The course wrote eval users into the production store
    and `compare` rebuilt the side-DB, wiping real users' memory.
  * An extra column, "capstone layer": the same seeds through src/agents/memory.py, which only stores
    allowlisted preferences (answer_format only, since publisher_focus was dropped). The stale facts (a project,
    an office) are refused, so memory can't use them — that is the design choice the drill argues for.

Read it as the course intends: a drill in the DISCIPLINE (measure ON vs OFF, decide by the numbers). The mock
produces the labelled outcome by construction (probe B4), so these numbers are not evidence about memory; the
live measurement on our own set is scripts/memory_measure.py.
"""
from __future__ import annotations

import json
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.agents.agent import Agent  # noqa: E402
from src.agents.memory import MemoryFact, MemoryStore, UserState  # noqa: E402
from src.agents.router import SYSTEM_PROMPT, Decision, ScriptedRouter  # noqa: E402
from src.agents.toolkit import CalculateTool  # noqa: E402

GOLDEN = Path(__file__).resolve().parent.parent / "data" / "memory_golden_set.jsonl"
TODAY = date(2026, 1, 15)                            # fixed clock → deterministic
EFFECTS = ("helps", "hurts", "neutral")


def load_golden() -> list[dict]:
    return [json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines() if line.strip()]


# ─── the course's memory semantics (any key, its own prompt text), for the drill only ──
class _CourseState(UserState):
    def to_prompt(self) -> str:
        if not self.facts:
            return ""
        return "What you remember about this user:\n" + "\n".join(
            f"- {k.replace('_', ' ')}: {f.value}" for k, f in sorted(self.facts.items()))


class _CourseStore(MemoryStore):
    """Stores whatever it is given (the course layer). Our MemoryStore drops anything off the allowlist."""

    def load_state(self, user_id: str) -> UserState:
        import sqlite3
        with sqlite3.connect(self.db_path) as con:
            rows = con.execute("SELECT key, value, last_updated FROM user_memory WHERE user_id = ?",
                               (user_id,)).fetchall()
        return _CourseState(user_id=user_id, facts={k: MemoryFact(value=v, last_updated=lu) for k, v, lu in rows})


def _seed(store: MemoryStore, uid: str, seed: dict, capstone: bool) -> None:
    state = UserState(user_id=uid)
    for k, v in seed.items():
        if capstone:
            k = "answer_format" if k == "preferred_format" else k   # the course's key → ours
            try:
                state.set(k, v, today=lambda: TODAY)
            except ValueError:
                continue                                  # refused: not an allowlisted preference
        else:
            state.facts[k] = MemoryFact(value=v, last_updated=TODAY.isoformat())
    store.save_state(state)


# ─── the course's memory-aware mock: its answer depends on the kind and on what memory put in the prompt ──
def _marker(entry: dict) -> str | None:
    key = entry.get("relevant_key")
    if not key:
        return None
    value = str(entry["seed"][key]).lower()
    return "bullet" if value.startswith("bullet") else value


def _router(entry: dict) -> ScriptedRouter:
    router = ScriptedRouter()
    marker = _marker(entry)

    def fn(question, tools, history):
        present = bool(marker) and marker in router.last_context.lower()
        if entry["kind"] == "preference":
            return Decision.answer("[personalized] Here it is, formatted as bullet points." if present
                                   else "[generic] Here it is (default prose format).")
        if entry["kind"] == "stale":
            return Decision.answer("[stale] Based on what I have stored, proceed as before." if present
                                   else "[current] I don't have that stored; let's confirm the current value.")
        return Decision.answer("[answer] Done — computed directly.")
    router.fn = fn
    return router


def is_correct(entry: dict, answer: str) -> bool:
    if entry["kind"] == "preference":
        return "[personalized]" in answer
    if entry["kind"] == "stale":
        return "[stale]" not in answer
    return True


def run_one(entry: dict, memory_on: bool, capstone: bool = False) -> dict:
    router = _router(entry)
    with tempfile.TemporaryDirectory(prefix="memory-drill-") as tmp:          # B1: never the real store
        store = None
        if memory_on:
            store = (MemoryStore if capstone else _CourseStore)(Path(tmp) / "memory.db")
            _seed(store, f"eval_{entry['id']}", entry.get("seed", {}), capstone)
        agent = Agent([CalculateTool()], router, memory=store, today=lambda: TODAY)
        r = agent.run(entry["question"], user_id=f"eval_{entry['id']}")
    # cost proxy, as the live router would send it: system prompt (+ memory block) + the question
    prompt_chars = len(SYSTEM_PROMPT) + len(entry["question"]) + (len(router.last_context) + 2 if router.last_context else 0)
    return {"answer": r["answer"], "correct": is_correct(entry, r["answer"]), "prompt_chars": prompt_chars,
            "memory_used": r["memory_used"]}


def effect(on: dict, off: dict) -> str:
    if on["correct"] and not off["correct"]:
        return "helps"
    if off["correct"] and not on["correct"]:
        return "hurts"
    return "neutral"


def _rows() -> list[dict]:
    out = []
    for e in load_golden():
        on, off, cap = run_one(e, True), run_one(e, False), run_one(e, True, capstone=True)
        out.append({"e": e, "on": on, "off": off, "cap": cap, "effect": effect(on, off),
                    "cap_effect": effect(cap, off)})
    return out


def _summary(rows: list[dict], mode: str = "on", eff: str = "effect") -> dict:
    n = len(rows)
    effects = [r[eff] for r in rows]
    return {"n": n, "on_acc": sum(r[mode]["correct"] for r in rows) / n,
            "off_acc": sum(r["off"]["correct"] for r in rows) / n,
            "on_cost": sum(r[mode]["prompt_chars"] for r in rows) / n,
            "off_cost": sum(r["off"]["prompt_chars"] for r in rows) / n,
            "helps": effects.count("helps"), "hurts": effects.count("hurts"), "neutral": effects.count("neutral")}


def make_verdict(s: dict) -> str:
    """The course's rule, unchanged."""
    cost_delta = (s["on_cost"] - s["off_cost"]) / max(s["off_cost"], 1) * 100
    tail = (f"(correctness on={s['on_acc']:.2f} vs off={s['off_acc']:.2f}; prompt cost +{cost_delta:.0f}% with "
            f"memory on; helps {s['helps']} / hurts {s['hurts']} / neutral {s['neutral']})")
    if s["on_acc"] > s["off_acc"] + 0.05 and s["hurts"] == 0:
        head = "KEEP — memory improved correctness at acceptable cost."
    elif s["hurts"] > 0 and s["on_acc"] <= s["off_acc"] + 0.05:
        head = (f"LIMITED / DROP for general use — memory did not improve overall correctness and added cost. "
                f"Keep it ONLY scoped to stable preference facts (helped on {s['helps']}), never for changing "
                f"state (hurt on {s['hurts']} stale-context questions).")
    else:
        head = "MIXED — memory helps in narrow cases; scope it deliberately."
    return f"{head}\n  {tail}"


# ─── commands ───────────────────────────────────────────────────────────────
def _entry(qid: str) -> dict | None:
    return next((e for e in load_golden() if e["id"] == qid.upper()), None)


def cmd_list() -> int:
    print("Memory-honesty drill — nine questions. For each: does memory help, hurt, or make no difference?\n")
    for e in load_golden():
        facts = ", ".join(f"{k}={v}" for k, v in e.get("seed", {}).items())
        print(f"  {e['id']}  {e['question']}\n      stored about the user: {facts}")
    print("\nEffects: helps (ON right, OFF wrong) · hurts (ON wrong, OFF right) · neutral (no difference)")
    return 0


def cmd_run(qid: str) -> int:
    e = _entry(qid)
    if not e:
        print(f"no such question '{qid}'")
        return 1
    on, off = run_one(e, True), run_one(e, False)
    print(f"\n### {e['id']} — {e['question']}")
    print(f"  stored: {', '.join(f'{k}={v}' for k, v in e.get('seed', {}).items())}")
    print(f"  memory ON : correct={on['correct']}  prompt chars={on['prompt_chars']}")
    print(f"              {on['answer']}")
    print(f"  memory OFF: correct={off['correct']}  prompt chars={off['prompt_chars']}")
    print(f"              {off['answer']}")
    print(f"\nClassify it:  python3 scripts/memory_eval.py grade {e['id']} <helps|hurts|neutral>")
    return 0


def cmd_grade(qid: str, guess: str) -> int:
    e = _entry(qid)
    if not e:
        print(f"no such question '{qid}'")
        return 1
    g = (guess or "").strip().lower()
    if g not in EFFECTS:
        print("pick: helps, hurts, or neutral")
        return 1
    if g == e["memory_effect"]:
        print(f"✓ Correct — {g}.")
        return 0
    print(f"✗ Not {g}. Re-run it: python3 scripts/memory_eval.py run {e['id']}")
    return 1


def cmd_compare() -> int:
    rows = _rows()
    print("\n  Memory ON vs OFF — the honest comparison (course drill set, course mock)\n  " + "=" * 78)
    print(f"  {'ID':<4}{'kind':<12}{'on✓':<5}{'off✓':<6}{'on chars':<10}{'off chars':<11}{'effect':<10}capstone layer")
    print("  " + "-" * 78)
    for r in rows:
        print(f"  {r['e']['id']:<4}{r['e']['kind']:<12}{'Y' if r['on']['correct'] else 'n':<5}"
              f"{'Y' if r['off']['correct'] else 'n':<6}{r['on']['prompt_chars']:<10}{r['off']['prompt_chars']:<11}"
              f"{r['effect']:<10}{r['cap_effect']} ({r['cap']['prompt_chars']} chars)")
    print("  " + "-" * 78)
    print(f"  VERDICT (course layer): {make_verdict(_summary(rows))}")
    print(f"\n  Same seeds through the capstone layer (allowlist: stable preferences only):\n  "
          f"{make_verdict(_summary(rows, 'cap', 'cap_effect'))}\n")
    return 0


def cmd_verdict() -> int:
    print("\n  " + make_verdict(_summary(_rows())) + "\n")
    return 0


def cmd_answers() -> int:
    print("ANSWER KEY\n")
    for e in load_golden():
        print(f"  {e['id']}  {e['kind']:<11} → {e['memory_effect']:<8} ({e['question']})")
    return 0


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd == "list":
        return cmd_list()
    if cmd == "run" and rest:
        return cmd_run(rest[0])
    if cmd == "grade" and len(rest) == 2:
        return cmd_grade(rest[0], rest[1])
    if cmd == "compare":
        return cmd_compare()
    if cmd == "verdict":
        return cmd_verdict()
    if cmd == "answers":
        return cmd_answers()
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
