# W13 Activity — the tool-design clinic

**Date:** 20/12/2026 · **Cohort member:** Bhanu Dabral · **Grader:** `python -m scripts.tool_clinic grade <case> <principle>`

**Method:** I classified the six cases from their definitions alone (name, description, parameters, idempotency,
symptom), before running the grader or the linter. The grader's verdicts are recorded below as printed.

## Part 1 — the six diagnoses

| Case | Symptom (one line) | Principle it breaks (my answer) | Grader | Why | The fix |
|------|--------------------|---------------------|-----|-----|---------|
| C1 | The model almost never calls it, and when it does, for the wrong things. | naming | ✓ correct | The description and schema are fine (weather for a city), but `data` is a noun that says nothing about the job. The model picks tools by name first, so it can't connect a weather question to `data`, and "data" sounds like it fits anything. | Rename it to a verb plus its object, e.g. `get_current_weather`, so the name and the description say the same thing. |
| C2 | The model passes wrong or missing arguments, and calls fail at runtime. | schema | ✓ correct | `filter` and `limit` have no types and nothing is required, so the model has to guess the shape of the filter (a string? a dict?) and whether a limit is needed. Nothing gets validated until the database call fails. | A Pydantic model with typed fields: e.g. `customer_id: str \| None`, `status: Literal[...] \| None`, `limit: int = 20` (1–100), with at least one filter required. Bad arguments are then rejected in `call()` before the query runs. |
| C3 | The model can't tell when to pick it versus another tool. | description | ✓ correct | "Gets the status." doesn't say the status of what, when to use it, or what comes back. With other tools next to it, the model has nothing to choose by. | Say what it covers, when to use it and when not, and what it returns, e.g. "Get the live health of one internal service (up / degraded / down) and its last incident. Use it for questions about whether a service is working now; not for order or delivery status." |
| C4 | On a retry after a timeout, users receive duplicate notifications. | idempotency | ✓ correct | Sending a notification changes the outside world, but the tool is marked `idempotent = True`. A loop that retries idempotent tools after a timeout sends the message again, even if the first one got through. | Mark it `idempotent = False` (it already has `has_side_effects = True`) so the loop never retries it blindly. If retries are needed, add an idempotency key (e.g. a request id) that the notification service uses to drop duplicates. |
| C5 | One tool tries to do three jobs; the model picks it unpredictably. | single responsibility principle | not accepted: "not a principle. Pick: naming, schema, description, idempotency" | `handle` covers three different jobs (look up an order, issue a refund, email the customer) behind one vague name and a single free-text `request`. The model can't tell which job a call will do, so it picks the tool for anything support-related. It also hides two side effects (a refund, an email) behind `idempotent = True` and `has_side_effects = False`. | Split it into three tools, each named for its one job: `get_order(order_id)`, `issue_refund(order_id, amount, reason)`, `email_customer(customer_id, subject, body)`. The lookup stays idempotent; the refund and the email are marked non-idempotent with side effects. |
| C6 | It gets selected for almost every question, crowding out better tools. | description | ✓ correct | "Any information … on any topic, at any time" tells the model this tool fits every question, so it wins over the specific tools that would answer better. | Narrow the description to what it actually covers, and say what not to use it for and which tool to use instead (the pattern in our `search_documents` description). |

Grader output: `docs/kpi/wk13-screenshots/08_clinic_grades.png`.

## Part 2 — what "good" looks like

`python -m scripts.tool_clinic lint good` — all four capstone tools pass all four principles:

| Tool | naming | schema | description | idempotency |
|---|---|---|---|---|
| search_documents | ✓ | ✓ | ✓ | ✓ |
| query_sql | ✓ | ✓ | ✓ | ✓ |
| calculate | ✓ | ✓ | ✓ | ✓ |
| search_web | ✓ | ✓ | ✓ | ✓ |

`run-all`: the reference tools lint clean and all six broken tools reproduce their flaw.

## Part 3 — one capstone tool to the four-principle standard

**`search_documents`** (`src/agents/toolkit/search_documents.py`):

| Principle | Definition |
|---|---|
| name | `search_documents`: a verb and its object, one job |
| schema | `query: str` (required) · `k: int = 3` (1–8) · `publisher: Literal["PDPC", "IMDA", "MAS", "AI Verify Foundation & IMDA"] \| None` · `min_year: int \| None` (2000–2100) |
| description | "Search the 15 Singapore AI and data-governance publications … Use this for what the documents SAY … Cite the chunk ids you rely on. Do NOT use it for counts, dates, versions or page numbers of the documents themselves (use query_sql), for arithmetic (use calculate), or for news and other countries' laws (use search_web)." |
| idempotency | `idempotent = True`, `has_side_effects = False`: a search only reads |

Lint: passes all four (`lint good`). Live selection: picked for 5/5 document questions in both KPI 5 runs.

**The principle I had to think hardest about (2–3 sentences):**

> The description. Most of the work was drawing the line with query_sql: a question like "when was the Veritas
> methodology published?" could be answered from a passage, but the date belongs to query_sql, so the description had
> to name what search_documents is NOT for and which tool to use instead. It was picked for 5/5 document questions in
> both live runs, but that set sits at the ceiling, so the description isn't really tested yet; the W14 harder set will
> tell.
