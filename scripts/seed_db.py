"""scripts/seed_db.py — W13: (re)build the side database the query_sql tool reads.

    python -m scripts.seed_db                                   # data/document_metadata.csv → data/capstone_side.db
    python -m scripts.seed_db --recount qdrant:capstone_chunks_v2   # refresh chunk_count from the live index first

Two tables in a local SQLite file (git-ignored; rebuilt from the tracked CSV, offline, $0):
  document_metadata  one row per corpus document: title, publisher, category, sector, year, issued, revised,
                     version, pages, chunk_count. Titles, dates, versions and pages come from
                     data/corpus/SOURCES.md (the PDFs' own covers); chunk_count from the live collection;
                     category is our label from the title (the chunk payload's doc_type is only "pdf").
  audit_log          every SQL query the agent runs, allowed, denied or failed (the audit rail).

The course seeds 12 made-up HR / IT / Finance documents; the capstone's table is its real corpus.
After a KB update (scripts/kb_update.py) chunk counts change: run with --recount so the two agree.
"""
from __future__ import annotations

import argparse
import csv
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

CSV_PATH = Path("data/document_metadata.csv")
DB_PATH = Path("data/capstone_side.db")
COLUMNS = ("source", "title", "publisher", "category", "sector", "year", "issued", "revised", "version",
           "pages", "chunk_count")
INT_COLUMNS = {"year", "pages", "chunk_count"}

SCHEMA = """
CREATE TABLE document_metadata (
    id           INTEGER PRIMARY KEY,
    source       TEXT NOT NULL UNIQUE,    -- the PDF file name (the chunk payload's "source")
    title        TEXT NOT NULL,
    publisher    TEXT NOT NULL,           -- PDPC | IMDA | MAS | AI Verify Foundation & IMDA
    category     TEXT NOT NULL,           -- guidelines, framework, notice, handbook, ...
    sector       TEXT NOT NULL,           -- cross-sector | financial
    year         INTEGER NOT NULL,        -- year of the version in the corpus
    issued       TEXT NOT NULL,           -- as printed: YYYY, YYYY-MM or YYYY-MM-DD
    revised      TEXT,                    -- latest revision date, if any
    version      TEXT,                    -- version number, if the document states one
    pages        INTEGER NOT NULL,
    chunk_count  INTEGER NOT NULL         -- live chunks in the collection
);
CREATE TABLE audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT NOT NULL,
    actor      TEXT NOT NULL,
    request    TEXT,
    sql        TEXT,
    decision   TEXT NOT NULL,             -- allowed | denied | error
    row_count  INTEGER,
    error      TEXT
);
"""


def read_rows(csv_path: Path = CSV_PATH) -> list[dict]:
    with csv_path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for c in COLUMNS:
            v = (r.get(c) or "").strip()
            r[c] = int(v) if c in INT_COLUMNS else (v or None)
    return rows


def seed(db_path: Path = DB_PATH, csv_path: Path = CSV_PATH) -> Path:
    """Rebuild the database from the CSV. The audit log starts empty."""
    rows = read_rows(csv_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)
    con.executemany(f"INSERT INTO document_metadata ({','.join(COLUMNS)}) VALUES ({','.join('?' * len(COLUMNS))})",
                    [tuple(r[c] for c in COLUMNS) for r in rows])
    con.commit()
    con.close()
    return db_path


def ensure_db(db_path: Path = DB_PATH, csv_path: Path = CSV_PATH) -> Path:
    """Build the database if it is missing (the API calls this at start-up). Never overwrites the audit log."""
    return db_path if db_path.exists() else seed(db_path, csv_path)


def recount(index_spec: str, csv_path: Path = CSV_PATH) -> dict[str, int]:
    """Re-read live chunk counts per document from the index and rewrite the CSV's chunk_count column."""
    from collections import Counter
    from src.rag.qdrant_store import open_index
    counts = Counter(c["source"] for c in open_index(index_spec).all_chunks())
    rows = read_rows(csv_path)
    missing = [r["source"] for r in rows if r["source"] not in counts]
    if missing:
        raise SystemExit(f"not in {index_spec}: {missing}")
    for r in rows:
        r["chunk_count"] = counts[r["source"]]
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows({c: ("" if r[c] is None else r[c]) for c in COLUMNS} for r in rows)
    return dict(counts)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--recount", metavar="INDEX", help="refresh chunk_count from an index, e.g. qdrant:capstone_chunks_v2")
    p.add_argument("--db", type=Path, default=DB_PATH)
    args = p.parse_args(argv)
    if args.recount:
        from dotenv import load_dotenv
        load_dotenv(".env")
        counts = recount(args.recount)
        print(f"chunk_count refreshed from {args.recount}: {sum(counts.values())} live chunks, {len(counts)} documents")
    path = seed(args.db)
    con = sqlite3.connect(path)
    n, pages, chunks = con.execute("SELECT COUNT(*), SUM(pages), SUM(chunk_count) FROM document_metadata").fetchone()
    con.close()
    print(f"side-DB built: {path} · document_metadata {n} rows ({pages} pages, {chunks} chunks) · audit_log empty")
    return 0


if __name__ == "__main__":
    sys.exit(main())
