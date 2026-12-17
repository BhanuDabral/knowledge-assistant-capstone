"""src/eval/results_store.py — W11: per-query eval results in data/answers.db, tagged by kb_version.

The course adds an `eval_results` table to results.db (scripts/init_results_db.py). In the capstone
results.db is the W2 batch-run file; every eval run since W5 lives in data/answers.db (eval_runs,
rag_runs), so the W11 table goes there too (decision: ADR 0001 §17). It is committed with the repo,
so a snapshot can be re-derived without a live re-run.

One row per (run_label, golden_id): cost, latency, cache hit, the four metric scores, the judge's
verdict and the run's provenance (mode, judge model, ragas version). Answers are stored; the
retrieved context text is not (it stays in the local rows file, data/eval_rows/<label>.json).
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

DEFAULT_DB = Path("data/answers.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS eval_results (
    run_label          TEXT    NOT NULL,
    kb_version         TEXT    NOT NULL,
    golden_id          TEXT    NOT NULL,
    mode               TEXT    NOT NULL,        -- live | offline-proxy
    question           TEXT    NOT NULL,
    answer             TEXT    NOT NULL,
    cache_hit          INTEGER NOT NULL,
    latency_ms         INTEGER NOT NULL,
    cost_usd           REAL    NOT NULL,
    faithfulness       REAL,                    -- NULL: not scored, or the judge call failed
    answer_relevance   REAL,
    context_precision  REAL,
    context_recall     REAL,
    accuracy           INTEGER,                 -- W5 judge (rubric v2), 1-4
    groundedness       INTEGER,
    task_success       INTEGER,                 -- KPI #1: accuracy >= 3 AND groundedness >= 3
    judge_model        TEXT,
    ragas_version      TEXT,
    created_at         TEXT    DEFAULT (datetime('now')),
    PRIMARY KEY (run_label, golden_id)
);
"""
_COLS = ("run_label", "kb_version", "golden_id", "mode", "question", "answer", "cache_hit", "latency_ms",
         "cost_usd", "faithfulness", "answer_relevance", "context_precision", "context_recall", "accuracy",
         "groundedness", "task_success", "judge_model", "ragas_version")


def init_db(db_path: str | Path = DEFAULT_DB) -> None:
    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA)


def write_rows(rows: list[dict], run_label: str, db_path: str | Path = DEFAULT_DB) -> int:
    """Persist one run (replaces earlier rows of the same label). Returns rows written."""
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute("DELETE FROM eval_results WHERE run_label = ?", (run_label,))
        conn.executemany(f"INSERT INTO eval_results ({', '.join(_COLS)}) VALUES ({', '.join('?' * len(_COLS))})",
                         [(run_label, r["kb_version"], r["id"], r["mode"], r["question"], r["answer"],
                           int(bool(r.get("cache_hit"))), int(r.get("latency_ms", 0)), float(r.get("cost_usd", 0.0)),
                           *(r.get("scores", {}).get(m) for m in ("faithfulness", "answer_relevance",
                                                                  "context_precision", "context_recall")),
                           r.get("accuracy"), r.get("groundedness"),
                           None if r.get("task_success") is None else int(r["task_success"]),
                           r.get("judge_model"), r.get("ragas_version")) for r in rows])
    return len(rows)


def read_run(run_label: str, db_path: str | Path = DEFAULT_DB) -> list[dict]:
    if not Path(db_path).exists():
        return []
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM eval_results WHERE run_label = ? ORDER BY golden_id", (run_label,))]
        except sqlite3.OperationalError:            # table not created yet
            return []


def runs_by_kb_version(db_path: str | Path = DEFAULT_DB) -> list[tuple]:
    """(kb_version, run_label, mode, rows, mean faithfulness, mean cost, mean latency) per run."""
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        return conn.execute(
            "SELECT kb_version, run_label, mode, COUNT(*), ROUND(AVG(faithfulness), 4), "
            "ROUND(AVG(cost_usd), 6), ROUND(AVG(latency_ms), 1) FROM eval_results "
            "GROUP BY kb_version, run_label ORDER BY kb_version, MIN(created_at)").fetchall()


def run_aggregates(run_label: str, exclude_ids: frozenset[str] = frozenset(),
                   db_path: str | Path = DEFAULT_DB) -> dict:
    """Mean of each metric (scored rows only) and the task-success rate for one stored run.

    exclude_ids: e.g. the edge entries, for the '18 answerable' population the thresholds use.
    """
    rows = [r for r in read_run(run_label, db_path) if r["golden_id"] not in exclude_ids]
    out = {"n": len(rows), "kb_versions": sorted({r["kb_version"] for r in rows})}
    for m in ("faithfulness", "answer_relevance", "context_precision", "context_recall"):
        vals = [r[m] for r in rows if r[m] is not None]
        out[m] = sum(vals) / len(vals) if vals else None
    flags = [r["task_success"] for r in rows if r["task_success"] is not None]
    out["task_success_rate"] = sum(flags) / len(flags) if flags else None
    return out
