# Capstone Milestone 3 — where each deliverable is

**Bhanu Dabral** · Enterprise Knowledge Assistant, scoped to Singapore AI & data governance (15 public IMDA, PDPC
and MAS publications) · Phase 3, W13–W18

The agent was built week by week (W13 tools → W14 failure defences → W15 memory → W16 LangGraph → W17 planning and
human approval → W18 injection defence), so some code lives under the names each week's lab used.

- **Every file the brief names exists at its path.** Where the code lives elsewhere, the named file re-exports it
  (the same objects, not copies), and `tests/test_m3_layout.py` checks that it does.
- **The full design is ADR 0004 Part A** (`docs/adr/0004-tool-architecture.md`).

## Deliverables

| # | Brief | File(s) | What is there | Tests |
|---|---|---|---|---|
| 1 | Tool integration layer | `src/agents/tools.py` → `src/agents/toolkit/` | 5 tools: search_documents, query_sql, calculate (the 3 core), search_web, send_answer_email; 4 make no model call. Pydantic `Args` (input) and `Output` (output) models; `Tool.invoke` → `ToolResult` with error_type validation · permanent · transient · timeout; declared `idempotent`; model-facing descriptions (`catalogue()`) | `tests/test_agents.py`, `tests/test_m3_layout.py`, `tests/test_clinic.py` |
| 2 | Agent loop | `src/agents/agent_loop.py` → `agent.py`, `defenses.py`, `planning.py` | intent classification (`classify_intent`: metadata · compute · web · content · email); tool selection by function calling; retry with backoff (idempotent tools only); per-attempt timeout (20 s); circuit breaker (3 failures → open 30 s → one trial); step budget `MAX_STEPS = 4`; failure-oriented design (ADR 0005) | `tests/test_agents.py`, `tests/test_defenses.py`, `tests/test_gauntlet.py`, `tests/test_m3_layout.py` |
| 3 | Memory module | `src/agents/memory.py` | long-term: allowlisted preference (answer format only), own DB, TTL 90 days, forget commands, `DELETE /memory/{id}`; short-term conversation memory **not used**, justified: `/agent` is single-turn. Rationale in ADR 0004 §M3.4 (detail: ADR 0006) | `tests/test_memory.py`, `tests/test_memory_scripts.py` |
| 4 | LangGraph workflow | `src/agents/graph.py` | `StateGraph` with typed `AgentState`; conditional routing; deterministic guardrail nodes `pii_check`, `step_limit`, `cost_limit`, `reflect`, `approval` (only `think` is agentic); the default runtime, with the raw loop as fallback (`PIPELINE_AGENT_RUNTIME=loop`) | `tests/test_graph.py` |
| 5 | Planner-executor + HITL | `src/agents/planner.py` → `planning.py` + graph; `src/agents/hitl.py` → `approvals.py` + graph | meta-decision (plan when ≥ 2 intents); advisory plan, validated (known tools, ≤ 4 steps); deterministic reflection (one retry); `interrupt()` approval gate for side-effecting tools, `POST /agent/approve`, audit log; typed streaming `POST /agent/stream` | `tests/test_planning.py`, `tests/test_hitl.py` |
| 6 | Prompt-injection defence | `src/agents/injection_defence.py` → `injection.py`; `tests/test_injection_defence.py` | context isolation (untrusted-data markers, forged-marker defusing); indirect injection + role override (quarantine patterns); exfiltration (allow-list before approval, output filter on egress arguments); system-prompt extraction (leak check on the answer); red-team `src/agents/redteam.py` | `tests/test_injection_defence.py` (39) |
| 7 | KPI dashboard | `docs/kpi/wk18-snapshot.md` | all 8 KPIs; weekly trend W12 (M2 baseline) → W18 → M3 check; each KPI's value, method, observations, improvement actions; decisions taken; improvement plan; rules `docs/kpi/m3-rules.md` | — |
| 8 | ADR 0004 | `docs/adr/0004-tool-architecture.md` | Part A (M3): context, tool architecture, agent framework selection, memory strategy, planner-executor + HITL, injection defence, alternatives, trade-offs, open items. Part B: the W13 record | — |
| 9 | DR #3 one-pager | `DR3_OnePager.pdf` (source `docs/dr/dr3-onepager.md`) | Phase 3 build; the 3 core tools and why; injection defence; KPI movement M2 → M3; failure modes defended; lessons and next steps. The long-form review record is `docs/dr/dr3-summary.md` + ADR 0001 §25 | — |

ADR 0001 (framing, KPIs, DR defences), ADR 0002 (API contract) and ADR 0003 (retrieval) are in `docs/adr/`, with
the week-by-week ADRs 0005–0008 that ADR 0004 Part A summarises.

Carried from DR #2: the document-update fix (ADR 0001 §19) was promised a run on the Qdrant Cloud cluster before
DR #3. Done 29/12/2026: `tests/test_tombstones.py` against the cluster, each test on a throwaway collection, 18/18;
the live collection counted before and after, unchanged (`docs/eval/runs/m3-cloud-lifecycle.md`).

## Success criteria

| Criterion | Evidence |
|---|---|
| Tool usage: executes approved tools | KPI 5 20/20 with 21/21 steps ok (`docs/eval/runs/m3-graph-kpi5.md`); a side-effecting tool runs only after a person approves that call (W17 R3: approve → 1 outbox row, reject → 0) |
| Agent loop: iterative reasoning and execution | think → tool → reflect → gate, up to 4 tool calls; both a raw loop (`agent.py`) and a LangGraph workflow (`graph.py`), held equal by tests |
| Memory: implemented or justified | limited long-term memory kept on evidence (ON vs OFF +2 / +3, no regression); short-term memory not used, with the reason (ADR 0004 §M3.4) |
| Security: defends against injection | offline worst-case model 0/5 → 5/5 safe with the three layers; live gpt-4o-mini 5/5, re-confirmed at M3 (`docs/eval/runs/m3-redteam-live.md`) |
| Evaluation: KPIs | all 8 KPIs real numbers, with trend, method, observations and actions (`docs/kpi/wk18-snapshot.md`) |
| Three tested tools; ≥ 2 non-LLM | 5 tools, each with tests; query_sql, calculate, search_web and send_answer_email make no model call |
| Guardrails (mandatory) | 5 deterministic nodes in the graph; SQL rails; allow-list; output filter; cost cap $0.002 |

## Where this differs from the brief, and why

| Brief | Here | Why |
|---|---|---|
| `src/agents/tools.py` holds the tools | `tools.py` gathers them; each tool is its own module in `src/agents/toolkit/` | one file per tool keeps each schema, description and test together; renamed from `tools/` at M3 so the brief's path can exist |
| `agent_loop.py`, `planner.py`, `hitl.py`, `injection_defence.py` hold the code | each re-exports the module the week's lab built (`agent.py` + `defenses.py`, `planning.py` + `graph.py`, `approvals.py` + `graph.py`, `injection.py`) | renaming working, tested modules would break five weeks of ADR and doc references for no behaviour change |
| `tests/test_injection_defence.py` under `src/tests/` in the folder sketch | `tests/test_injection_defence.py` at the repo root | the brief's section 6 names `tests/test_injection_defence.py`; every test in this repo lives in `tests/` |
| "Design and implement 3 tools" | 5 tools | the 3 core tools are search_documents, query_sql and calculate; search_web and send_answer_email were added by the W13 and W17 labs |
| Confidence threshold logic | thresholds in code: ≥ 2 intents → plan; reflection retries only empty or bad-argument results; step and cost caps. No numeric answer-confidence score that escalates to a person | not built (ADR 0004 §M3.9 item 1); human approval is triggered by the tool contract (`has_side_effects`) |
| Input filtering; output formatting attacks | tool inputs: schema + allow-list + output filter before any call; the user's question is PII-scrubbed. No pattern filter on the user's own instructions; the final answer is checked for a prompt leak, not for markdown links or images | not built (ADR 0004 §M3.9 items 2–3); direct attacks rely on the model, which refused S1 live in W18 and at M3 |
| KPIs 1–4 measured this week | carried from W11/W12 (`/ask` unchanged since then) | Phase 3 changed only `/agent`; re-measuring an unchanged path costs money and shows nothing new |

## Run it

```bash
pip install -r requirements.txt            # + requirements-ingest.txt for Presidio (name detection) and the kb scripts
python -m pytest tests -q                  # 465 offline tests, no API key needed (+ `pytest eval`: 27)
cp .env.example .env                       # add OPENAI_API_KEY, QDRANT_URL, QDRANT_API_KEY for the live system
uvicorn api.main:app --port 8000           # API; then in a second terminal: streamlit run ui/app.py → "Agent (W13)" mode
python scripts/m2_check.py                 # M2 readiness checks (still pass)
python -m scripts.cloud_lifecycle_check   # lifecycle tests on the Qdrant server in .env, throwaway collections only ($0)
```

The corpus PDFs are public but not included (official URLs in `data/corpus/SOURCES.md`). No keys are included.
