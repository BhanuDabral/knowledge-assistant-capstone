# Capstone Milestone 4 — where each deliverable is

**Bhanu Dabral** · Enterprise Knowledge Assistant, scoped to Singapore AI & data governance (15 public IMDA, PDPC
and MAS publications) · Phase 4, W19–W22 · **Single-agent path** · DR #4 held: **90/100**

Phase 4 asked whether this assistant should become a multi-agent system. The measurements said no (ADR 0001 §26–§29), so
M4 is one agent, made safer, load-tested and easier to debug. The deliverables below are the five steps of Part B in the Week 22
lab guide.

## Deliverables

| # | Lab guide | File(s) | What is there | Tests |
|---|---|---|---|---|
| 1 | M4 artifact: justified single agent | ADR 0001 §26, `docs/wk19-comparison.md`, `docs/wk19-single-agent-refactor.md` | A supervisor with 3 workers, costed on 26 real questions: 1.9–2.4× the model calls; 24 of 26 questions need one worker | `tests/test_multiagent_compare.py` |
| 1 | 2–3 better tools | `src/agents/better_tools.py`, ADR 0001 §27, `docs/kpi/wk20-snapshot.md` | Two tools built and measured: accuracy unchanged, cost ×1.60, so they are **off by default** (`PIPELINE_AGENT_TOOLS=better` turns them on) | `tests/test_better_tools.py` |
| 1 | Defenses | `src/agents/coordination.py` and `src/agents/approvals.py` (W21), `src/agents/injection.py` (W18), `docs/wk21-defenses.md`, `docs/wk18-defenses.md` | Provenance check, repeat-call breaker, approval lease and lock; three injection layers | `tests/test_coordination.py`, `tests/test_injection_defence.py` |
| 1 | All 8 KPIs | `docs/kpi/wk22-snapshot.md` | M2 → M3 → M4, with how each value was obtained | — |
| 2 | Load test with Locust | `locustfile.py`, `scripts/load_test.py`, `docs/wk22-load-test.md`, `docs/wk22-load-runs/` | Required run (5 users, 60 s, live): 0% errors, p95 3.8 s. At 50 live users it exposed a bug that froze the API; after the fix p95 went from 7.1 to 3.5 s. Answers "where would it break at 50? 200?" | `tests/test_load.py` |
| 3 | Failure taxonomy review #2 | `docs/wk22-taxonomy-review.md` | 29 failure modes from W14–W22 in 5 categories, each with its defense and test, and 4 gaps | named in the file |
| 4 | ADR v4 and KPI trajectory | `docs/adr/0001-capstone-framing.md` §29–§30 | Architecture, load result, defenses map, KPIs M3 → M4; status "v4 (M4) — Defended at DR #4"; the review's scores and my responses | — |
| 5 | DR #4 one-pager | `DR4_OnePager.pdf` (source `docs/dr/dr4-summary.md`) | The decision, diagram, defenses, capacity and 8 KPIs, with the KPIs updated after the review | — |

Also from the Week 22 lab: record and replay of agent runs (`src/debug/replay.py`, `docs/wk22-debug-runs/`,
`tests/test_replay.py`) and the debugging drill (`docs/wk22-debugging-drill.md`).

## "Done when" checklist

| Item | Evidence |
|---|---|
| Both notebooks run green, all 4 exercises in each | Done; the notebooks are course material and are not included here |
| M4 artifact passes `eval/`; 8 KPIs committed | `pytest eval`: 27 passed, 1 skipped (that test only applies to a new golden-set run) |
| Real Locust run, with interpretation | `docs/wk22-load-test.md` |
| Failure taxonomy review #2 | `docs/wk22-taxonomy-review.md` |
| ADR v4, one-pager, peer dry run, DR #4 held | All done; 90/100 (ADR 0001 §30) |

## After DR #4

The review's main point was answer quality: `/ask` succeeded on only 8 of 20 golden questions. ADR 0001 §30.1 has the plan and its
result: **13 of 20** now succeed, and 15 of 20 new questions (12 before the change). Full result and limits:
`docs/kpi/task-success-snapshot.md`.

The one-pager and `docs/kpi/wk22-snapshot.md` show the new figures. The scores and feedback in ADR 0001 §30 refer to the version
presented at the review, when task success was 0.40.

## Open, and known limits

- **Accuracy target of 3.0 not met:** 2.90 on the golden set, 3.15 on the new questions. The next cause is ranking.
- **The multi-agent cost is modelled** on 26 real traces. The multi-agent version was not built.
- **Capacity:** 50 live users are measured. About 200 per process is an estimate. `/agent` has not been load-tested live.
  The load test was run before the answer fix and not repeated.
- **Load rule L3 was missed as written:** before the fix, throughput levelled off at 6.8 requests/s, just below the predicted 7–11.
- **KPIs 1–3 of `/agent` are carried** from W20. For `/ask` they were measured again on 30/12/2026.
- The remaining open items are in ADR 0001 §29.7.

## Run it

```bash
pip install -r requirements.txt
python -m pytest tests -q
python -m pytest eval -q
cp .env.example .env
uvicorn api.main:app --port 8000
```

The tests need no API key: 594 pass, then 27 pass and 1 is skipped. For the live system, add `OPENAI_API_KEY`, `QDRANT_URL` and
`QDRANT_API_KEY` to `.env`, then run `streamlit run ui/app.py` in a second terminal. The load test uses its own environment
(`requirements-load.txt`; commands in the README, Week 22).

The corpus PDFs are public but not included (official URLs in `data/corpus/SOURCES.md`). No keys are included.
