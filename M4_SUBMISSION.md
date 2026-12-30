# Capstone Milestone 4: where each deliverable is

**Bhanu Dabral** · Singapore AI & Data Governance Assistant (15 public IMDA, PDPC and MAS publications) · Phase 4, W19–W22 ·
DR #4 held: **90/100**

**The decision: the capstone stays a single agent** (outcome B, justified absence). A supervisor with two workers was built and run on the same questions.
Its slowest answers took 2.2 times as long, and no answer KPI was shown to be better.

## Deliverables

| # | The brief asks for | File | What is there |
|---|---|---|---|
| 1 | A working multi-agent experiment | `experiments/multi-agent/` | A LangGraph supervisor with a retrieval worker and a tool worker (194 lines), and the script that runs and compares both versions. Tests: `tests/test_multi_agent_experiment.py` |
| 2 | KPI comparison | `docs/experiments/m4-multi-agent.md` | Side-by-side table, observations, conclusion, limits. Rules written before the runs: `docs/experiments/m4-rules.md`. Numbers per question: `docs/eval/runs/m4-compare.md` |
| 3 | KPI snapshot | `docs/kpi/wk22-snapshot.md` | All 8 KPIs: value, comparison with the alternative, observations, M2 → M3 → M4 trend, recommendations |
| 4 | ADR 0005 | `docs/adr/0005-multi-agent-decision.md` | Context, decision, rationale, results, alternatives, trade-offs, conditions for revisiting |
| 5 | DR #4 one-pager | `DR4_OnePager.pdf` (source `docs/dr/dr4-onepager.md`) | One page, 467 words |

Also required: ADRs `0001` to `0004` in `docs/adr/`. The longer review summary is `docs/dr/dr4-summary.md`.

## Success criteria

| Criterion | Evidence |
|---|---|
| The experiment runs | Four runs of 46 questions, none crashed (`docs/eval/runs/m4-*.md`) |
| Same questions for both versions | 20 golden, 20 tool and 6 multi-step |
| A decision based on evidence | Three rules fixed first; the team fails the latency rule |
| The three conditions for multi-agent | ADR 0005 §3: cross-domain routing, no; parallel tools, rarely; distinct reasoning chains, no |
| Failure modes on both sides, with defenses | ADR 0005 §6; all 29 failure modes: `docs/wk22-taxonomy-review.md` |
| Concrete conditions for revisiting | ADR 0005 §7 |

## Open, and known limits

- **One of the two team runs has no judge score.** The OpenAI account ran out of credit at the last step. The team's task success is therefore from
  one run. The decision does not depend on it, because the latency rule fails without the judge.
- **The question sets are small.** The single agent's own two runs differ by 4 successes, so the report claims only that the team is not shown to be better.
- **Judge accuracy target of 3.0 not met by `/ask`:** 2.90 on the golden set, 3.15 on new questions. The next cause is ranking.
- **`/agent` has no fallback model** and has not been load-tested live. For `/ask`, 50 live users are measured and about 200 is an estimate.
- **The scores in ADR 0001 §30 refer to the version presented at the review,** when `/ask` task success was 0.40 (now 0.65) and the multi-agent cost was modelled.
- Other open items: ADR 0001 §29.7.

## What differs from the brief

- **ADR 0005** was the failure-oriented design until M4. It is now **ADR 0009**, so that 0005 is the multi-agent decision.
- **The single-agent column** comes from runs on the same day as the team's, not from M3, so both versions met the same conditions.

## Also in this milestone (Week 22 lab)

| Item | Where |
|---|---|
| Load test: 50 live users, p95 7.1 → 3.5 s after one fix | `docs/wk22-load-test.md`, `locustfile.py` |
| Failure taxonomy review #2 | `docs/wk22-taxonomy-review.md` |
| Two better tools, measured and left off | `src/agents/better_tools.py`, ADR 0001 §27 |
| Coordination defenses | `src/agents/coordination.py`, `docs/wk21-defenses.md` |
| Record and replay of agent runs | `src/debug/replay.py`, `docs/wk22-debug-runs/` |
| After DR #4: `/ask` task success 8 → 13 of 20 | `docs/kpi/task-success-snapshot.md`, ADR 0001 §30.1 |

## Run it

```bash
pip install -r requirements.txt
python -m pytest tests -q
python -m pytest eval -q
cp .env.example .env
uvicorn api.main:app --port 8000
```

The tests need no API key: 623 pass, then 27 pass and 1 is skipped. For the live system, add `OPENAI_API_KEY`, `QDRANT_URL` and `QDRANT_API_KEY` to
`.env`, then run `streamlit run ui/app.py` in a second terminal. To run the experiment, see `experiments/multi-agent/README.md`.

The corpus PDFs are public but not included (official URLs in `data/corpus/SOURCES.md`). No keys are included.
