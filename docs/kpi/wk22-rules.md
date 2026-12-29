# W22 rules — written before the load runs

Written on 2026-12-29, before any load run and before any change to application code. Budget approved: about
$0.15–0.25 live; I stop at **$0.40**.

Already measured before these rules were written (one probe of the live `/ask` stages, under $0.001):

| Stage | Time |
|---|---|
| Embed the question (OpenAI) | 390–710 ms (first call 1.5 s) |
| Search (Qdrant Cloud) | 108–127 ms (first call 237 ms) |
| Generate: first token / whole answer | 1.2–1.9 s / 3.2–4.0 s |
| Longest event-loop freeze during `retrieve()` | **112 ms** |

## The prediction being tested

In dense mode (the default), `retrieve()` in `src/rag/naive_rag.py` calls Qdrant **synchronously inside an async
handler**. While one user's search is on the network, the API can do nothing for anyone else. So `/ask` should be
capped at about 1 / 0.11 s ≈ **9 requests/s**, whatever the number of users. A user who waits 1–3 s between
questions makes a request about every 6 s, so the cap should bite between 50 and 60 users and be obvious at 200.

## The setup

- `locustfile.py`: 5 in-corpus questions chosen at random, 1–3 s between questions, `POST /ask`.
- **A request fails** if the status is not 200, **or** the stream ends without its passages footer. `/ask` sends its
  200 before the model answers, so a rate limit in the middle of an answer still looks like a 200.
- **Latency** is the time to the last byte of the answer. The time to the first token is recorded separately.
- **Live** = the real OpenAI and Qdrant Cloud. **Stub** = the same API code against local stand-ins with the
  latencies above (`scripts/load_stub.py`), $0. The stub has no rate limits, so it shows only our own code's limits.
- One API process on this laptop, which also runs Locust.

## Rules

| # | Rule | Judged on |
|---|---|---|
| L1 | At the required load (5 users, 60 s, cache off): error rate **≤ 1%** and p95 **< 10 s** (ADR 0001 §5, KPI 3) | live |
| L2 | **The knee** is the first step where the error rate is above 1%, or p95 is more than **2×** the 5-user p95 | live and stub, separately |
| L3 | The blocking-call diagnosis is **confirmed** if stub throughput stops growing between 50 and 200 users, at 7–11 requests/s | stub |
| L4 | A fix ships only if, on the stub at 200 users, throughput rises **≥ 1.5×**, p95 falls, and errors stay ≤ 1%; **and** all 20 golden questions retrieve the same chunk ids as before | stub + live retrieval |
| K1 | KPI 5 after W22: strict selection **≥ 19/20**, **0** false blocks | live, `w22-graph-kpi5` |

KPIs 1–4 are carried, with their source named. A fix that passes L4 returns the same passages to the same prompt,
so it cannot change them.
