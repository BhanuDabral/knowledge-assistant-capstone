# M4 — one agent against a supervisor with two workers

Runs: m4-single-1 (2026-12-30 17:56), m4-single-2 (2026-12-30 18:04), m4-team-1 (2026-12-30 18:00), m4-team-2 (2026-12-30 18:07). Written by `experiments/multi-agent/run_experiment.py compare`; no model calls.

| | Single, each run | Team, each run | Single, mean | Team, mean | Team ÷ single |
|---|---|---|---|---|---|
| Task success, of 20 | 7 · 11 | 6 · not judged | 9 | 6 | 0.67× |
| Task success without refusals of answerable questions, of 20 | 6 · 10 | 6 · not judged | 8 | 6 | 0.75× |
| Judge accuracy (1–4) | 2.40 · 2.70 | 2.20 · not judged | 2.55 | 2.20 | 0.86× |
| Grounded answers by the judge, of 20 | 9 · 12 | 8 · not judged | 10.5 | 8 | 0.76× |
| Faithfulness (RAGAS) | 0.57 · 0.68 | 0.66 · 0.65 | 0.63 | 0.66 | 1.05× |
| Retrieval page hit, of 18 | 13 · 14 | 12 · 13 | 13.5 | 12.5 | 0.93× |
| Tool selection (KPI 5), of 20 | 20 · 20 | 20 · 20 | 20 | 20 | 1.00× |
| Tool steps that ran | 100.0% · 100.0% | 95.7% · 95.6% | 100.0% | 95.6% | 0.96× |
| Cost per query | $0.000532 · $0.000560 | $0.000595 · $0.000595 | $0.000546 | $0.000595 | 1.09× |
| Latency p50, s | 3.94 · 4.87 | 8.02 · 7.62 | 4.41 | 7.82 | 1.77× |
| Latency p95, s | 7.11 · 8.25 | 14.46 · 20.05 | 7.68 | 17.25 | 2.25× |
| Model calls per question | 2.15 · 2.20 | 4.20 · 4.17 | 2.17 | 4.19 | 1.93× |
| Golden questions answered with no tool | 0 · 0 | 0 · 0 | 0 | 0 | — |
| Declined, of 20 | 5 · 4 | 4 · not judged | 4.5 | 4 | 0.89× |
| Stopped by a limit, of 46 | 0 · 0 | 1 · 1 | 0 | 1 | — |
| Multi-step: facts found, of 5 checkable | 5 · 5 | 3 · 3 | 5 | 3 | 0.60× |
| Multi-step: cost | $0.000836 · $0.000840 | $0.000864 · $0.000837 | $0.000838 | $0.000850 | 1.01× |
| Multi-step: model calls | 4.33 · 4.33 | 6.17 · 6.17 | 4.33 | 6.17 | 1.42× |
| Multi-step: mean seconds | 6.81 · 7.42 | 10.52 · 11.11 | 7.12 | 10.82 | 1.52× |

**Not judged: m4-team-2.** Rows that need the judge use the other runs only, and D1 is open. D2 and D3 do not need the judge.

- The team succeeds in every judged run, the single agent in none: none
- The single agent succeeds in every judged run, the team in none: g014

| Rule | Pass |
|---|---|
| D1 | open |
| D2 | yes |
| D3 | **no** |

**Decision by the rules: keep the single agent.**

| Question | m4-single-1 | m4-single-2 | m4-team-1 | m4-team-2 |
|---|---|---|---|---|
| g001 | ✗ | ✗ | ✗ | — |
| g002 | ✗ | ✓ | ✗ | — |
| g003 | ✗ | ✗ | ✗ | — |
| g004 | ✗ | ✗ | ✗ | — |
| g005 | ✗ | ✗ | ✗ | — |
| g006 | ✓ | ✓ | ✓ | — |
| g007 | ✗ | ✓ | ✗ | — |
| g008 | ✗ | ✗ | ✗ | — |
| g009 | ✓ | ✓ | ✓ | — |
| g010 | ✗ | ✗ | ✗ | — |
| g011 | ✗ | ✗ | ✗ | — |
| g012 | ✓ | ✓ | ✓ | — |
| g013 | ✓ | ✓ | ✓ | — |
| g014 | ✓ | ✓ | ✗ | — |
| g015 | ✗ | ✓ | ✗ | — |
| g016 | ✗ | ✗ | ✗ | — |
| g017 | ✗ | ✗ | ✗ | — |
| g018 | ✗ | ✓ | ✗ | — |
| g019 | ✓ | ✓ | ✓ | — |
| g020 | ✓ | ✓ | ✓ | — |
