# M4 multi-agent experiment

The capstone's agent rebuilt as a **supervisor with two workers** in LangGraph, and run against the shipped single agent on the
same questions. It is an experiment: nothing in `api/` or `src/` imports it.

- Result and conclusions: [`docs/experiments/m4-multi-agent.md`](../../docs/experiments/m4-multi-agent.md)
- Rules, written before the runs: [`docs/experiments/m4-rules.md`](../../docs/experiments/m4-rules.md)
- Decision: [ADR 0005](../../docs/adr/0005-multi-agent-decision.md)

```mermaid
graph LR
  Q[question] --> P[pii_check] --> S{supervisor}
  S -->|task| R[retrieval_worker<br/>search_documents] -->|report| S
  S -->|task| T[tool_worker<br/>SQL · calculate · web · email] -->|report| S
  S -->|budget used up| L[limit] --> F[finish<br/>leak + citation check]
  S -->|answer| F --> A[answer]
```

| File | What it does |
|---|---|
| `supervisor.py` | The graph. The supervisor chooses a worker, never a tool, and sees the workers' reports, never the passages |
| `run_experiment.py` | `run` asks 46 questions of one version; `compare` applies the rules and writes `docs/eval/runs/m4-compare.md` |

**Shared by both versions:** the model, the five tools, the Qdrant collection, the retry and injection defenses, and the limit of
4 tool calls per question. **Limits only the team has:** 3 hand-offs and $0.004 per question.

## Run it

The tests need no API key:

```bash
python -m pytest tests/test_multi_agent_experiment.py -q
```

The runs need the keys in `.env` and cost money: about $0.03 per run of the single agent and $0.07 of the team. RAGAS adds about $0.22
per run and the judge about $0.08. A run is never overwritten, so use a new number.

```bash
python experiments/multi-agent/run_experiment.py run --arm single --n 3
python experiments/multi-agent/run_experiment.py run --arm team --n 3
../.venvs/ragas-eval/bin/python scripts/run_ragas_eval.py score --label m4-team-3 --metrics faithfulness
python scripts/run_ragas_eval.py report --label m4-team-3
python experiments/multi-agent/run_experiment.py compare --runs 3
```

`compare` needs both versions scored and judged. Repeat the two scoring commands for `m4-single-3`.
