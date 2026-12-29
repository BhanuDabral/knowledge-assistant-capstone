"""src/eval/results_store.py — W11: per-query eval results in data/answers.db, tagged by kb_version.

The course adds an `eval_results` table to results.db (scripts/init_results_db.py). In the capstone
results.db is the W2 batch-run file; every eval run since W5 lives in data/answers.db (eval_runs,
rag_runs), so the W11 table goes there too (decision: ADR 0001 §17). It is committed with the repo,
so a snapshot can be re-derived without a live re-run.

One row per (run_label, golden_id): cost, latency, cache hit, the four metric scores, the judge's
verdict and the run's provenance (mode, judge model, ragas version; W20: path = which app path answered,
ask | single_agent_w18 | better_tools_single_agent, the lab's results.db `path` column, here per ADR 0001 §17). Answers are stored; the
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
    declined           INTEGER,                 -- DR #2: 1 declined, 0 answered, NULL not labelled yet
    path               TEXT,                    -- W20: ask | single_agent_w18 | better_tools_single_agent
    PRIMARY KEY (run_label, golden_id)
);
"""
_COLS = ("run_label", "kb_version", "golden_id", "mode", "question", "answer", "cache_hit", "latency_ms",
         "cost_usd", "faithfulness", "answer_relevance", "context_precision", "context_recall", "accuracy",
         "groundedness", "task_success", "judge_model", "ragas_version", "declined", "path")


def init_db(db_path: str | Path = DEFAULT_DB) -> None:
    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(eval_results)")}
        if "declined" not in cols:                  # DR #2 migration: tables created before the column existed
            conn.execute("ALTER TABLE eval_results ADD COLUMN declined INTEGER")
        if "path" not in cols:                      # W20 migration: every run before W20 went through /ask
            conn.execute("ALTER TABLE eval_results ADD COLUMN path TEXT")
            conn.execute("UPDATE eval_results SET path = 'ask' WHERE path IS NULL")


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
                           r.get("judge_model"), r.get("ragas_version"),
                           None if r.get("declined") is None else int(r["declined"]),
                           r.get("path") or "ask") for r in rows])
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


ANSWER_METRICS = ("faithfulness", "answer_relevance")       # read the answer text: undefined for a decline


def run_aggregates(run_label: str, exclude_ids: frozenset[str] = frozenset(),
                   db_path: str | Path = DEFAULT_DB) -> dict:
    """Mean of each metric (scored rows only) and the task-success rate for one stored run.

    exclude_ids: e.g. the edge entries, for the '18 answerable' population the thresholds use.
    DR #2: faithfulness and answer relevance are averaged over ANSWERED rows only. RAGAS scores a decline 0 on
    relevance, so one honest "I don't know" on a retrieval miss read as a wrong answer (prompt-v3-1, g011).
    Declines are counted separately (`declines`, gated in eval/thresholds.json "_refusals"); task success and the
    retrieval metrics still use every row. Unlabelled rows (declined NULL) count as answered.
    """
    rows = [r for r in read_run(run_label, db_path) if r["golden_id"] not in exclude_ids]
    out = {"n": len(rows), "kb_versions": sorted({r["kb_version"] for r in rows}),
           "declines": sum(r.get("declined") == 1 for r in rows),
           "unlabelled": sum(r.get("declined") is None for r in rows)}
    answered = [r for r in rows if r.get("declined") != 1]
    for m in ("faithfulness", "answer_relevance", "context_precision", "context_recall"):
        vals = [r[m] for r in (answered if m in ANSWER_METRICS else rows) if r[m] is not None]
        out[m] = sum(vals) / len(vals) if vals else None
    flags = [r["task_success"] for r in rows if r["task_success"] is not None]
    out["task_success_rate"] = sum(flags) / len(flags) if flags else None
    return out


def set_declined(run_label: str, labels: dict[str, bool], db_path: str | Path = DEFAULT_DB) -> int:
    """Store decline labels for an existing run ({golden_id: declined}). Returns rows updated."""
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        return sum(conn.execute("UPDATE eval_results SET declined = ? WHERE run_label = ? AND golden_id = ?",
                                (int(v), run_label, gid)).rowcount for gid, v in labels.items())


def refusal_counts(run_label: str, edge_ids: frozenset[str], db_path: str | Path = DEFAULT_DB) -> dict:
    """Safe refusal, measured apart from answer quality: out-of-scope (edge) entries declined, answerable declined."""
    rows = read_run(run_label, db_path)
    edge = [r for r in rows if r["golden_id"] in edge_ids]
    ans = [r for r in rows if r["golden_id"] not in edge_ids]
    return {"edge_n": len(edge), "edge_declined": sum(r.get("declined") == 1 for r in edge),
            "answerable_n": len(ans), "answerable_declined": sum(r.get("declined") == 1 for r in ans),
            "answerable_declined_ids": [r["golden_id"] for r in ans if r.get("declined") == 1],
            "unlabelled": sum(r.get("declined") is None for r in rows)}
