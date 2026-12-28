# Runbook — SQL as a tool, safely (W13)

The agent's `query_sql` tool (`src/agents/toolkit/query_sql.py`) lets the model write SQL against the side-DB
`data/capstone_side.db` (rebuilt from `data/document_metadata.csv` by `python -m scripts.seed_db`).

## The rails, in the order a query meets them

| # | Rail | What it stops | Where |
|---|---|---|---|
| 1 | **Keyword check** (`is_read_only`): one statement, starting SELECT / WITH; no write or DDL keyword outside string literals | DELETE / DROP / multiple statements / `WITH … DELETE` / PRAGMA, with a clear reason the model can read | course rail, capstone literal fix |
| 2 | **Authorizer** (`sqlite3.set_authorizer`): reads of `document_metadata` only; SELECT and functions allowed, every other action denied | a write rail 1 missed; any SELECT of `audit_log` or `sqlite_master` | capstone |
| 3 | **Read-only connection** (`mode=ro` URI + `PRAGMA query_only`) | any write that rails 1 and 2 missed | capstone |
| 4 | **Row cap** (50) | huge result sets flooding the model's context | course |
| 5 | **Audit log**: every query, `allowed` / `denied` / `error`, with the purpose phrase and reason | silent misuse; it is the record you investigate from | course |

Only the audit insert uses a writable connection, and it never runs model-written SQL.

## Checks

```bash
python -m scripts.seed_db                                        # fresh DB, empty audit log
pytest tests/test_agents.py -q -k "sql or guard or read_only or audit"
sqlite3 data/capstone_side.db "SELECT ts, decision, substr(sql,1,60), error FROM audit_log ORDER BY id DESC LIMIT 20"
```

## If something looks wrong

- **A `denied` you didn't expect** (a legitimate SELECT refused): read `error` in the audit row. Rail 1 reasons
  name the keyword; rail 2 says "only these tables can be queried". Widen `QUERYABLE_TABLES` only with a test.
- **An `allowed` write** should be impossible (three rails). Stop the API, keep `data/capstone_side.db` for the
  investigation, re-seed a fresh copy, and add the query as a failing test before fixing.
- **Counts disagree with the collection** after a KB update: `python -m scripts.seed_db --recount qdrant:capstone_chunks_v2`
  (re-seeding empties the audit log: copy it first if it matters).

## Data in the audit log

It stores the model's SQL and its purpose phrase, which can echo a user's question. Treat it as user data: it is
git-ignored, the agent cannot read it (rail 2), and retention/PII rules arrive with W28 (compliance). Writes for
the agent are out of scope until W18 (injection defences + human approval).
