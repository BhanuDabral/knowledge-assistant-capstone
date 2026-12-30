# DR #4 — Singapore AI & Data Governance Assistant — One agent, on the evidence

**Bhanu Dabral** · Milestone 4 · DR #4: 90/100 · KPIs and multi-agent test updated after the review, 30/12/2026 · Evidence: ADR 0005, ADR 0001 §26–§30

## 1. The multi-agent decision: I chose one agent

| Week | What I tested | Result |
|---|---|---|
| W19 | A supervisor with 3 workers, modelled on 26 real questions | **1.9–2.4×** the model calls, about 2× the latency. 24 of 26 questions need only one worker |
| W20 | The same agent with two better tools | Accuracy unchanged (1.97 → 1.97), cost **×1.60**. Left off by default |
| W21 | Coordination failures injected into the one agent | 5 of 5 blocked or bounded; **0** false blocks in 40 live runs |
| W22 | Load and debuggability | 50 live users, p95 **3.5 s**, 0 errors |
| M4 | A supervisor with 2 workers, built and run on 46 questions | No answer KPI shown to be better; p95 **2.2×** (7.7 → 17.3 s), cost +9% |

**What would change my mind:** questions that routinely need two sources at once, a role that needs a different model, or
an injection that gets past all three layers.

## 2. Architecture

```mermaid
graph LR
  U[user] -->|/ask| C[cache] --> S[search<br/>+ neighbouring passages] --> L[gpt-4o-mini] --> U
  U -->|/agent| P[PII check] --> M[memory] --> PL[plan] --> G{step + cost<br/>budget}
  G --> T[think<br/>gpt-4o-mini] -->|read-only tool| X[tool + defenses] --> R[reflect] --> G
  T -->|send email| A[approval<br/>15-min lease] --> X
  T -->|answer| F[citation + leak check] --> U
```

Only `think` decides freely. The generated LangGraph diagram is in `docs/wk17-agent-graph.md`.

## 3. Failures and defenses: 29 modes, each with a test

| Category | Modes | Main defenses |
|---|---|---|
| Transient | 4 | retry (idempotent tools only), timeout |
| Permanent | 5 | schema check, fail fast |
| Silent | 7 | citation guard, reflection, partial answers |
| Cascading | 7 | circuit breaker, provenance check, budgets, lease, locks |
| Adversarial | 6 | quarantine, allow-list, output filter, human approval |

## 4. Load test and capacity (Locust, `/ask`)

| Users | Before the fix: p95 · first token | After: p95 · first token | Errors |
|---|---|---|---|
| 5 (live, 60 s) | 3.5 s · 1.3 s | 3.8 s · 1.2 s | 0 |
| **50 (live)** | **7.1 s · 5.0 s** | **3.5 s · 1.2 s** | 0 |
| 200 (stub) | 28 s · 25 s | 4.8 s · 2.2 s | 0 |

The load test found that one user's search froze the server for everyone. The fix was one line.
**Capacity: 50 users measured, about 200 estimated** for one process. Beyond that I need a second process, and approvals
must first move out of memory. Cost: **$1.34 per 10,000 requests**. Measured before the answer fix (section 6), which adds about $0.00004 each.

## 5. Eight KPIs, M2 → M3 → M4

| KPI | M2 | M3 | M4 |
|---|---|---|---|
| 1 Task success (`/ask`) | 0.40 | 0.40 | **0.65** · `/agent` 0.30–0.50 |
| 2 Grounded rate (`/ask`) | 0.66–0.69 | 0.66–0.69 | **0.77–0.78** |
| 3 Hallucination (`/ask`) | 0.31–0.34 | 0.31–0.34 | **0.22–0.23** |
| 4 Retrieval hit@3 | 0.83 | 0.83 | 0.83 (same passages, 20/20) |
| 5 Tool success | – | 20/20 | **20/20** |
| 6 Cost per query | `/ask` $0.00017 | `/agent` $0.00044 | `/ask` $0.00019–0.00024 · `/agent` **$0.00044** |
| 7 Latency p50 / p95, s | `/ask` 2.8–3.1 / 3.3–3.5 | `/agent` 2.90 / 6.05 | `/ask` 3.0–3.1 / 3.7–5.6 · `/agent` **2.83 / 5.52** |
| 8 Escalation | – | 0/20 | **0/20** |

## 6. Where I expect to be challenged

- **"Task success is still only 0.65."** Correct, up from 0.40 at the review: each passage now comes with its neighbours. New questions
  went from 12 to 15 of 20. Judge accuracy is 2.90, still under the 3.0 target. Two causes are left: ranking,
  and answers that go wrong with the right passage.
- **"Did you test multi-agent, or only model it?"** I built and ran it. Cost rose only 9%, not the double I
  modelled; latency and no better answers rule it out.
- **"Is 200 users real?"** No, it is an estimate from a stub and the account's limits. 50 is measured.
