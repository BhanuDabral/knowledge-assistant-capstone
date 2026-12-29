# W22 — Load test of `/ask` with Locust

**Result.** At the required load (5 users, 60 s) `/ask` had **0% errors, p50 2.3 s and p95 3.5 s**. At 50 users the
test exposed a bottleneck in our own code: one user's search froze the server for everyone. A one-line fix cut the
50-user p95 from **7.1 s to 3.5 s** and the wait for the first token from **5.0 s to 1.2 s**. After the fix, 50 live
users look the same as 5. My estimate is that one API process reaches its limit at about **200 users**.

Rules and prediction, written before the runs: [kpi/wk22-rules.md](kpi/wk22-rules.md). Raw numbers:
[wk22-load-runs/](wk22-load-runs/). Load file: `locustfile.py`. Date: 2026-12-29.

## The required run: 5 users, 60 seconds, 5 questions, live

| | Requests | Req/s | p50 | p95 | p99 | First token p50 | Errors | Cost |
|---|---|---|---|---|---|---|---|---|
| Before the fix (`live-5u-before`) | 67 | 1.10 | 2.3 s | 3.5 s | 4.9 s | 1.3 s | 0% | $0.0091 |
| **Shipped code** (`live-5u-after`) | 66 | 1.08 | **2.3 s** | **3.8 s** | 8.9 s | 1.2 s | **0%** | $0.0091 |
| Shipped code, cache on (`live-5u-cache`) | 112 | 1.86 | 0.38 s | 2.1 s | 2.9 s | 0.38 s | 0% | $0.0011 |

- At 5 users the fix changes nothing, as expected: searches rarely overlap. The p99 of 66 requests is one request, so
  8.9 s against 4.9 s is one slow answer.
- The cache row is a best case. Five questions repeat constantly here; real users ask more varied ones (3 of 20
  paraphrases hit the cache in W10).

## More users

**Live** (real OpenAI and Qdrant Cloud, cache off):

| Users | Req/s before → after | p50 | p95 | First token p50 | Errors · 429s |
|---|---|---|---|---|---|
| 10 | – → 2.21 | – → 2.2 s | – → 3.1 s | – → 1.2 s | 0 · 0 |
| 20 | – → 4.28 | – → 2.3 s | – → 3.4 s | – → 1.2 s | 0 · 0 |
| **50** | 6.29 → **10.78** | 5.5 → **2.2 s** | 7.1 → **3.5 s** | 5.0 → **1.2 s** | 0 · 0 |

**Stub** (the same API code; OpenAI and Qdrant replaced by local stand-ins with the measured latencies, no rate limits):

| Users | Req/s before → after | p50 | p95 | Errors |
|---|---|---|---|---|
| 5 | 0.76 → 0.72 | 4.2 → 4.1 s | 4.6 → 4.4 s | 0 |
| 20 | 2.76 → 2.87 | 4.7 → 4.2 s | 5.3 → 4.5 s | 0 |
| 50 | 5.19 → 7.38 | 6.5 → 4.1 s | 9.7 → 4.5 s | 0 |
| 100 | 6.10 → 14.45 | 13.0 → 4.2 s | 17.0 → 4.6 s | 0 |
| **200** | 6.79 → **28.53** | 27.0 → **4.2 s** | 28.0 → **4.8 s** | 0 |
| 400 | – → 45.08 | – → 5.9 s | – → 8.5 s | 0 |
| 800 | – → 48.29 | – → 10.0 s | – → 19.0 s | 0.1% (1 of 1,620, HTTP 500) |

The stand-ins answer more slowly than OpenAI did during the live runs (4.1 s against 2.3 s), so compare each table
with itself, not with the other one.

## The bottleneck, in five steps

1. **Reproduce.** 50 live users: the first token went from 1.3 s to 5.0 s. On the stub at 200 users it was 25 s.
2. **Trace.** No errors and no 429s, so no provider was refusing us. The extra time came *before* the first token.
3. **Isolate.** `retrieve()` in `src/rag/naive_rag.py` called Qdrant directly inside an async handler. For ~110 ms per
   request, the API could serve nobody else.
4. **Fix.** `await asyncio.to_thread(index.search, …)`: the search waits in a thread and the event loop stays free.
   The other retrieval modes already did this; the default mode did not.
5. **Verify.** `tests/test_load.py::test_one_users_search_does_not_freeze_the_others` failed before (0.77 s) and passes
   now. On the stub at 200 users, throughput rose **4.2×**. All 20 golden questions retrieve the same chunk ids, so
   answers and KPIs 1–4 cannot change.

The bug had been there since W7, when search moved to Qdrant Cloud. No test and no eval could see it, because they send one question at a
time.

## Where would it break at 50 users? At 200?

- **50 users: it doesn't.** Measured live, p95 3.5 s, no errors.
- **200 users: at the edge** (an estimate, not a live run). 50 users made 10.8 requests/s, so 200 would make about
  **43 requests/s**. Two limits sit close to that:

| Limit | Value | Load from 200 users |
|---|---|---|
| One API process | flattens at **45–48 req/s** (stub, 400–800 users) | ~43 req/s: about 90–95% |
| OpenAI tokens, `gpt-4o-mini`, this account | 2,000,000 per minute | ~43 × 60 × 620 tokens ≈ 1.6 M: about 80% |
| OpenAI requests, this account | 5,000 per minute | ~2,600: about 50% |

  (620 tokens per request is worked out from the measured cost. The two OpenAI limits come from its response headers.)

- **What to do before 200 users:** run a second API process for `/ask`. That is not free: paused approvals and their
  leases live in one process's memory (ADR 0001 §28), so `/agent` must stay on one process until they move to a shared
  store. The cache also helps, by as much as questions repeat.

## Cost

907 live requests cost $0.1212: **$0.000134 per request**, or **$1.34 per 10,000 requests** (about $40 a month at
10,000 a day). These five questions are cheaper than the golden set ($0.00017, W11).

## The rules, checked

| Rule | Result | Pass |
|---|---|---|
| L1 · 5 users: errors ≤ 1%, p95 < 10 s | 0%; 3.5 s before, 3.8 s shipped | ✓ |
| L2 · the knee | live: **50** before, not reached by 50 after · stub: **50** before, **800** after | reported |
| L3 · diagnosis confirmed if stub throughput stops growing at 7–11 req/s | 5.2 → 6.1 → **6.8** req/s for 4× the users: nearly flat, but **below the range I predicted** | ✗ as written |
| L4 · fix ships if ≥ 1.5× throughput at 200, lower p95, errors ≤ 1%, same retrieval | 4.2×, 28 → 4.8 s, 0%, 20/20 identical | ✓ |

**Why L3 missed.** I counted only the 110 ms search. Each request also uses about 20 ms of server time for everything
else (1 / 48 req/s after the fix), and Locust averages over the slow finish of the run. The diagnosis stands because L4
tested it directly: removing the blocking call removed the ceiling.

## Limits of this test

- Locust, the stand-ins and the API shared one laptop, so the 400–800 user figures are a floor for the API, not a
  server's capacity.
- The live steps above 5 users ran for 30 s each. They would not show a slow leak.
- Only `/ask` was loaded. `/agent` makes 2–5 model calls per question and was not tested.
- The one HTTP 500 at 800 stub users was not investigated: it is 16× the largest load run live.
- Locust rounds percentiles to two significant digits.

The first command is free. The second is live and costs about $0.01.

```bash
python -m scripts.load_test --mode stub --users 5,50,200 --seconds 25
python -m scripts.load_test --mode live --users 5 --seconds 60 --label my-run
```
