"""eval_results in data/answers.db: one row per (run, question), tagged by kb_version."""
from src.eval import results_store as rs


def _rows(kb="kb@1", faith=0.9):
    return [{"id": f"g00{i}", "kb_version": kb, "mode": "live", "question": "q", "answer": "a", "cache_hit": i == 1,
             "latency_ms": 100 * i, "cost_usd": 0.0001, "scores": {"faithfulness": faith, "answer_relevance": None},
             "task_success": i != 2} for i in range(1, 4)]


def test_write_read_replace_and_aggregate(tmp_path):
    db = tmp_path / "answers.db"
    assert rs.write_rows(_rows(), "run-a", db) == 3
    assert rs.write_rows(_rows(faith=0.5), "run-a", db) == 3            # same label: replaced, not doubled
    assert len(rs.read_run("run-a", db)) == 3
    agg = rs.run_aggregates("run-a", db_path=db)
    assert agg["faithfulness"] == 0.5 and agg["answer_relevance"] is None
    assert agg["task_success_rate"] == 2 / 3 and agg["kb_versions"] == ["kb@1"]
    assert rs.run_aggregates("run-a", frozenset({"g002"}), db)["task_success_rate"] == 1.0


def test_runs_are_grouped_by_kb_version(tmp_path):
    db = tmp_path / "answers.db"
    rs.write_rows(_rows("kb@1"), "run-a", db)
    rs.write_rows(_rows("kb@2"), "run-b", db)
    assert [r[0] for r in rs.runs_by_kb_version(db)] == ["kb@1", "kb@2"]
    assert rs.read_run("missing", tmp_path / "nope.db") == []
