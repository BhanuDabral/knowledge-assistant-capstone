# W22 debug runs — the two loops W21 left open

W21 ended with two questions that used all 4 steps and never answered, with the seven-tool agent. It asked what the model
was looking for, and whether a "same topic" detector was worth building. Both runs were turned into recordings and
**replayed with no model call** (`scripts/replay_run.py`). Each replay gave the same trace 3 times out of 3.

New passages per step, by exact chunk id:

| Run | Step 1 | Step 2 | Step 3 | Step 4 | Reading |
|---|---|---|---|---|---|
| **doc_1** "What are the four FEAT principles?" | search: 4 new | context: 5 new | search: 2 new | search: **0 new** | going in circles |
| **doc_4** "What must a bank do under FSM-N05?" | search: 5 new | context: 5 new | context: 1 new | context: 2 new | **not a loop**: paging through a 12-chunk section, 6 at a time |

- **No step failed.** `failure_stage()` finds nothing in either run. The failure is silent: only the new-passage count
  shows it.
- **They need different fixes.** doc_1 already had what it needed at step 1: the base agent answered correctly from the
  same four passages (`w21-graph-kpi5`). doc_4 was reading a section longer than one read returns.
- **A "same topic" detector is not worth building.** Counting new passages is exact and needs no similarity threshold,
  but it would have fired on doc_1 only at step 4, when the budget was already spent, and never on doc_4.
- **What would help both** (not built): when the budget runs out, make one last call that must answer and cannot use a
  tool. It costs one more model call and needs its own rules and golden-set run. The default five-tool agent had no
  such stops in W21 or W22, so this is not urgent.
- **doc_1 happens again.** A fresh live run on 2026-12-29 made the same four calls, but step 4's arguments were slightly
  different. Same failure, different text: that is why the decisions must be recorded.

| File | What it is |
|---|---|
| `doc_1.jsonl`, `doc_4.jsonl` | the replayed traces: tools, arguments, chunk ids, sizes. No corpus text |
| `doc_4-injected.jsonl` | doc_4 with one bug injected (a year filter that matches nothing). The origin is step 1; W21's provenance check then blocks steps 2–4 |

**Cost of one doc_1 run** (`replay_run.py cost`): 4 model calls, $0.001645. Deciding on searches took 78% of it. The
default agent answers the same question for $0.00048.

**Structure, not text.** The same 20 KPI-5 questions ran live at M3, W21 and W22, at temperature 0. The tools and their
order matched on **20/20** in every pair. The answer text was identical on only **13/20** (M3 and W21), **12/20** (W21
and W22) and **10/20** (M3 and W22).
