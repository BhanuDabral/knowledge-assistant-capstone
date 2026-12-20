# Tool-design principles (W13)

When an agent picks the wrong tool, the fix is almost never a bigger model: it is the tool's definition.
`python -m scripts.tool_clinic lint <target>` checks the four below.

| Principle | Good | The linter checks |
|---|---|---|
| **Naming** | a specific verb, `snake_case`, one job: `query_sql`, `search_documents` | lower snake_case; starts with an action verb; not vague (`data`, `handle`, `process`) |
| **Schema** | a Pydantic model: every field typed, required ones required, sensible defaults, enums where the values are known | every parameter declares a type (`type`, or `anyOf` / `enum` / `$ref`, which is how Pydantic renders `Optional[...]`) |
| **Description** | written for the model: what it does, **when to use it, when not to** (and which tool instead), what it returns | ≥ 40 characters; a "use this / returns / do not use" cue; not over-broad ("any question") |
| **Idempotency** | declared; anything with a side effect is `idempotent=False` (and gets a dedupe key before any retry) | declared at all; never `idempotent=True` with side effects |

## The capstone's four tools

| Tool | Name | Schema | Description says when NOT to use it | Idempotent |
|---|---|---|---|---|
| `search_documents` | verb + object | query, k (1–8), publisher (enum of the 4 stored values), min_year | counts/dates/versions → query_sql; arithmetic → calculate; news/other laws → search_web | yes (reads) |
| `query_sql` | verb + object | sql, purpose | document CONTENTS → search_documents | yes (SELECT only) |
| `calculate` | verb | expression | looking up facts | yes |
| `search_web` | verb + object | query, max_results (1–5) | when search_documents or query_sql can answer | yes (reads) |

All four pass `lint good`. The linter is a floor, not proof: KPI 5 (`scripts/selection_eval.py --llm`) measures
whether the descriptions actually steer the model.
