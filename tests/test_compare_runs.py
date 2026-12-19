"""tests/test_compare_runs.py — the DR #2 paired comparison (scripts/compare_runs.py) on a synthetic answers.db."""
import sqlite3

import pytest

from scripts.compare_runs import load_runs, paired, render, sign_test, summarise

COLS = "run_label, golden_id, task_success, faithfulness, context_recall, context_precision, latency_ms, cost_usd, cache_hit"


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "answers.db"
    conn = sqlite3.connect(path)
    conn.execute(f"CREATE TABLE eval_results ({COLS})")
    # q1 lost, q2 gained, q3 both succeed, q4 (edge) flips within A
    outcomes = {"a1": [1, 0, 1, 0], "a2": [1, 0, 1, 1], "b1": [0, 1, 1, 0], "b2": [0, 1, 1, 0]}
    for label, ts in outcomes.items():
        for i, t in enumerate(ts, 1):
            conn.execute(f"INSERT INTO eval_results ({COLS}) VALUES (?,?,?,?,?,?,?,?,?)",
                         (label, f"q{i}", t, 0.5 + 0.1 * i, 0.4, None if i == 3 else 0.3, 1000 * i, 0.0001, 0))
    conn.commit()
    conn.close()
    return path


def test_sign_test_exact_values():
    assert sign_test(0, 0) == 1.0
    assert sign_test(4, 2) == pytest.approx(0.6875)
    assert sign_test(6, 0) == pytest.approx(2 / 64)
    assert sign_test(3, 3) == 1.0


def test_paired_movement_and_variability(db):
    runs = load_runs(db, ["a1", "a2", "b1", "b2"])
    rows = {r["id"]: r for r in paired(runs, ["a1", "a2"], ["b1", "b2"])}
    assert rows["q1"]["move"] == "lost" and rows["q2"]["move"] == "gained" and rows["q3"]["move"] == "both succeed"
    assert rows["q4"]["unstable_a"] and not rows["q4"]["unstable_b"] and rows["q4"]["move"] == "lost"


def test_summary_states_n_and_excludes_unanswerable(db):
    s = summarise(load_runs(db, ["a1"])["a1"], frozenset({"q4"}))
    assert s["task_success"] == (2, 4) and s["faith_all"][1] == 4 and s["faith_ans"][1] == 3
    assert s["precision_ans"][1] == 2                     # NULL (not scored) is not counted as a zero
    assert s["p95"] == 4.0 and s["n_cold"] == 4


def test_render_reports_pooled_pp_and_the_caveat(db):
    out = render(load_runs(db, ["a1", "a2", "b1", "b2"]), ["a1", "a2"], ["b1", "b2"], "k3", "k5", frozenset({"q4"}))
    assert "k3 5/8 → k5 4/8 (-12.5 pp)" in out
    assert "q4 ⚠ unanswerable" in out and "not independent" in out


def test_missing_label_fails_loudly(db):
    with pytest.raises(SystemExit, match="nope"):
        load_runs(db, ["nope"])
