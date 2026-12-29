# W20 paired comparison: `single_agent_w18` vs `better_tools_single_agent`

Rules: [docs/kpi/wk20-rules.md](../../kpi/wk20-rules.md), written before these runs. Produced by `scripts/compare_paths.py` from the scored rows; no model calls.

## Per run

| Measure | `wk20-agent-base-1` | `wk20-agent-base-2` | `wk20-better-tools-1` | `wk20-better-tools-2` |
|---|---|---|---|---|
| Judge accuracy (18 answerable) | 1.94 | 2.00 | 2.06 | 1.89 |
| Task success (18 answerable) | 4/18 | 5/18 | 5/18 | 3/18 |
| Task success (all 20) | 6/20 | 7/20 | 7/20 | 5/20 |
| Faithfulness (answered rows) | 0.668 | 0.541 | 0.630 | 0.618 |
| Cost / query | $0.000605 | $0.000610 | $0.001012 | $0.000926 |
| Latency p50 / p95 (s) | 4.3 / 8.7 | 4.8 / 8.3 | 5.0 / 9.7 | 4.8 / 9.3 |
| Tool calls / question | 1.20 | 1.20 | 1.65 | 1.50 |
| get_passage_context calls | 0 | 0 | 10 | 8 |
| Tool execution success | 1.000 | 1.000 | 1.000 | 1.000 |
| Escalations on answerable | 0 | 0 | 0 | 0 |
| Escalated (ids) | none | none | none | none |
| Declined (ids) | g004, g007, g013, g014, g019, g020 | g004, g007, g013, g019, g020 | g007, g014, g017, g019, g020 | g007, g014, g017, g019, g020 |
| Stopped early (ids) | none | none | g014, g017 | g014, g017 |

## Paired, per question (18 answerable; a path counts only when both its runs agree)

- fixed (fail ×2 base → pass ×2 better): none
- broken (pass ×2 base → fail ×2 better): none
- pass on both paths: g006, g009, g012
- fail on both paths: g001, g003, g004, g005, g007, g008, g010, g013, g014, g016, g017, g018
- unstable (the two runs of one path disagree): g002, g011, g015

## Rules

| Rule | Value | Pass |
|---|---|---|
| B1 | accuracy -0.00 · task success -0.5 questions · paired regressions 0 | ✗ |
| B2 | escalations on answerable per run: 0, 0 | ✓ |
| B3 | faithfulness 0.604 → 0.624 (+0.020) | ✓ |
| B4 | cost $0.000607 → $0.000969 (×1.60) · p95 8.5 s → 9.5 s (×1.11) | ✗ |
| B5 | tool ok per run: 1.000, 1.000 · blocked: 0, 0 | ✓ |

**Decision (fixed in the rules):** a safety/cost rule failed (B4) → the default stays base; a fix and re-run are a new decision.
