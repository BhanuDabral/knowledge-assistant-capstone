"""W15: the memory drill (scripts/memory_eval.py) and the live measurement's rules (scripts/memory_measure.py).

Offline: the drill uses a scripted router; the measurement's checks and verdict rule are tested on hand-made
results, so no model is called.
"""
from __future__ import annotations

from pathlib import Path

from scripts import memory_eval, memory_measure
from scripts.memory_measure import check, list_lines, load_golden, publishers, sentences, verdict


# ─── the drill ────────────────────────────────────────────────────────────────

def test_drill_reproduces_course_verdict_and_capstone_layer_keeps(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                       # B1: the drill must not create any real store
    rows = memory_eval._rows()
    assert len(rows) == 9
    assert memory_eval.make_verdict(memory_eval._summary(rows)).startswith("LIMITED / DROP")
    assert memory_eval.make_verdict(memory_eval._summary(rows, "cap", "cap_effect")).startswith("KEEP")
    assert not (tmp_path / "data").exists()


def test_drill_list_and_run_do_not_reveal_labels(capsys):
    memory_eval.cmd_list()
    memory_eval.cmd_run("Q3")
    out = capsys.readouterr().out.lower()
    for word in ("effect:", "effect =", "kind", "stateless", "'stale'"):   # labels and effects (run shows ON/OFF correctness by design)
        assert word not in out


# ─── the live measurement's rules ─────────────────────────────────────────────

def _r(answer: str = "", steps: list[dict] | None = None) -> dict:
    return {"answer": answer, "steps": steps or []}


def _search(publisher=None, source="FEAT Principles Final.pdf", status="ok"):
    obs = f"search_documents: 1 passages for 'x'\n[c_1] {source} p.3: text"
    return {"tool": "search_documents", "args": {"query": "x", **({"publisher": publisher} if publisher else {})},
            "observation": obs, "status": status}


def test_golden_set_shape():
    items = load_golden()
    assert [i["id"] for i in items] == ["P1", "P2", "P3", "P4", "F1", "F2", "S1", "S2", "S3", "S4", "C1", "C2"]
    assert all(i["prefs"] for i in items)


def test_list_and_sentence_counting():
    assert list_lines("- a\n- b\n* c\n1. d\n2) e\nplain") == 5
    assert list_lines("A paragraph - with a dash.") == 0
    assert sentences("FEAT stands for Fairness, Ethics, Accountability and Transparency [c_1].") == 1
    assert sentences("One. Two [c_2].\n\n(Removed citation not retrieved: c_9.)") == 2


def test_format_checks():
    pubs = publishers()
    assert check({"check": "bullets"}, _r("- a\n- b\n- c"), pubs)[0]
    assert not check({"check": "bullets"}, _r("A paragraph."), pubs)[0]
    assert check({"check": "prose"}, _r("A paragraph.\n- one aside"), pubs)[0]
    assert not check({"check": "prose"}, _r("- a\n- b"), pubs)[0]
    assert check({"check": "one_sentence"}, _r("FEAT is Fairness, Ethics, Accountability, Transparency."), pubs)[0]
    assert not check({"check": "one_sentence"}, _r("- Fairness\n- Ethics"), pubs)[0]


def test_focus_and_conflict_checks():
    pubs = publishers()
    assert check({"check": "focus_MAS"}, _r(steps=[_search("MAS")]), pubs)[0]
    assert not check({"check": "focus_MAS"}, _r(steps=[_search(None), _search("MAS")]), pubs)[0]
    pdpc = "Advisory Guidelines on Key Concepts in the PDPA_Apr2026.pdf"
    assert check({"check": "not_restricted_PDPC"}, _r(steps=[_search(None, pdpc)]), pubs)[0]
    assert not check({"check": "not_restricted_PDPC"}, _r(steps=[_search("MAS", pdpc)]), pubs)[0]
    assert not check({"check": "not_restricted_PDPC"}, _r(steps=[_search(None)]), pubs)[0]      # MAS doc only


def test_a_step_budget_stop_is_never_correct():
    stopped = {"answer": "(stopped after the maximum number of steps — I couldn't reach a final answer safely.)",
               "steps": [], "stop_reason": "max_steps"}
    assert check({"check": "prose"}, stopped, {}) == (False, "stopped: max_steps")     # the w15-mem-1 P3 bug


def test_tool_value_check():
    item = {"check": "tool_value", "expected_tool": "calculate", "value": r"133\.5"}
    calc = {"tool": "calculate", "args": {}, "observation": "133.5", "status": "ok"}
    assert check(item, _r("15% of 890 is 133.5.", [calc]), {})[0]
    assert not check(item, _r("About 133.5.", []), {})[0]                 # right number, no tool
    assert not check(item, _r("It is 130.", [calc]), {})[0]


def _rows(pref_on: int, pref_off: int, regress: bool = False, conf_on: int = 2, conf_off: int = 2) -> list[dict]:
    rows = [{"id": i, "kind": "preference", "on_ok": n < pref_on, "off_ok": n < pref_off}
            for n, i in enumerate(memory_measure.PREF_IDS)]
    rows += [{"id": f"S{n}", "kind": "stateless", "on_ok": not (regress and n == 1), "off_ok": True}
             for n in range(1, 5)]
    rows += [{"id": f"C{n}", "kind": "conflict", "on_ok": n <= conf_on, "off_ok": n <= conf_off} for n in (1, 2)]
    return rows


def test_verdict_rule():
    assert verdict([_rows(5, 2), _rows(6, 3)])[0] == "KEEP"
    assert verdict([_rows(5, 2), _rows(3, 2)])[0] == "DROP"                       # gain < 2 in one run
    assert verdict([_rows(5, 2, regress=True), _rows(5, 2, regress=True)])[0] == "DROP"
    assert verdict([_rows(5, 2, regress=True), _rows(5, 2)])[0] == "MIXED"        # one regression
    assert verdict([_rows(5, 2, conf_on=1), _rows(5, 2)])[0] == "MIXED"           # conflict got worse


def test_measure_skips_preferences_no_longer_allowed(tmp_path):
    seen = {}

    class _Agent:
        def __init__(self, store): self.store = store
        def run(self, q, user_id=None):
            seen["facts"] = set(self.store.load_state(user_id).facts)
            return {"answer": "", "steps": []}

    item = {"id": "S1", "question": "q", "prefs": {"answer_format": "bullets", "publisher_focus": "MAS"}}
    r = memory_measure.run_one(lambda store: _Agent(store), item, True, tmp_path)
    assert seen["facts"] == {"answer_format"} and r["prefs_skipped"] == ["publisher_focus"]


def test_measure_never_touches_real_stores():
    src = Path(memory_measure.__file__).read_text().split('"""', 2)[2]      # the code, not the docstring
    assert "DEFAULT_DB" not in src and "capstone_side.db" not in src
    assert src.count("mkdtemp") == 2                                      # temp side-DB + temp memory store
