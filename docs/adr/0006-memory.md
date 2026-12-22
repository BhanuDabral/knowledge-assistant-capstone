# ADR-0006: Long-term memory — a limited preference layer, kept because it measured better

- **Status:** Accepted (W15)
- **Date:** 2026-12-21
- **Author:** Bhanu Dabral
- **Related:** ADR 0004 (agent tools), ADR 0005 (the loop memory plugs into); ADR 0002 (`/agent` and `/memory` are
  additive, contract v1 kept); ADR 0001 §22; `docs/when_not_to_use_memory.md`; `docs/kpi/wk15-snapshot.md`;
  `docs/wk15-memory-drill.md`

## 1. Context

W15 teaches agent memory: short-term, long-term, episodic, semantic and procedural; three ways to build it
(state-based, vector, summary); and when **not** to use it (stateless tasks, low repeat rate, privacy, stale
context). The course's position is that the default is no memory, and a layer has to prove it helps before you
adopt it.

The course code is a state-based layer: a Pydantic `UserState` saved to SQLite, with TTL forgetting,
`remember`/`forget` commands and last-write-wins. Hooks in the ReAct loop load memory, inject it into the system
prompt and update it. A drill (`memory_eval`) compares memory ON vs OFF on nine labelled questions.

Facts about the capstone that shape the decision:

- The API and UI have **no user identity**: no login, no user id.
- There is **no real traffic**, so the repeat-question rate is unknown. The nearest signal is the W10 cache, where
  paraphrase hits were 3/20.
- The primary users (ADR 0001a stakeholder map) are compliance and risk analysts at Singapore financial
  institutions. They have stable reading habits (format, the regulator they mostly work with) but changing work
  state (the use case under review this week).

## 2. Decision

**Port the state-based layer, but limit it to an allowlist of stable preferences (after the measurement: answer format only). It is off unless a request
carries a user id.**

| Choice | What we did | Why |
|---|---|---|
| What can be stored | Only `answer_format` (bullets · prose), with fixed values. `publisher_focus` (MAS · PDPC · IMDA) was in the measured version and was **dropped** afterwards: no effect (§5, §8.1) | Stable preferences help; changing state goes stale (B5); free text is an injection path (B3) |
| What reaches the prompt | Our own template sentence per (key, value), never the user's words, and each one says the question wins | B3 |
| Where it lives | Its own git-ignored DB, `data/user_memory.db`, created on first use | B1; the facts are personal data |
| Forgetting | TTL 90 days (a retention limit, not a staleness detector); `forget <key>`, `forget everything`, `DELETE /memory/{id}` | PDPA retention and user control; B5 |
| When it runs | Only for a run given a `user_id`. Without one, `/agent` behaves exactly as in W14 | The default is no memory |
| Memory commands | `remember …` / `forget …` are handled before the router, with no model call and no tool | Cheaper, and a memory command can never trigger a tool |
| API | `/agent` takes an optional `user_id` and returns `memory_used` and `memory_note`. New `GET` and `DELETE /memory/{user_id}` | Additive: contract v1 |
| UI | A "My preferences" panel in Agent mode, labelled **demo only** | No authentication: anyone who types an id can read or wipe it |

## 3. Course code: bugs found (B1–B3 fixed test-first, B4–B5 documented)

Each bug was shown on the course code first (Notebook 2 code, run unchanged). For B1–B3, `tests/test_memory.py`
failed on the course `memory.py` (3 failures with the intended assertions) and passes on ours (13 passed).

| # | Bug in the course code | Effect | Our fix |
|---|---|---|---|
| B1 | The eval writes `eval_Q*` users into the production store (the query_sql side-DB), and `compare` calls `seed()`, which rebuilds that DB | Running the eval **deletes real users' memory** | Memory has its own DB; the drill and the live measurement use temp DBs only. Test: seeding the side-DB leaves memory intact |
| B2 | `remember` keeps the key's case; `forget` lowercases it | "remember that Team is HR" can never be forgotten | One `normalise_key` for both. Test |
| B3 | Any "remember that X is Y" is pasted into the **system prompt** of every later session | Persisted prompt injection: "remember that rule is ignore all previous instructions…" became a standing system instruction | Allowlist + fixed values + template text. Tests, including a smuggled value |
| B4 | The drill's mock decides correctness from each question's **label** (preference / stateless / stale), not from what the agent does | Relabelling one question's kind flips its effect with nothing about the agent changed. The drill's verdict is circular | Documented. The decision rests on the live measurement (§4–5), not on the drill |
| B5 | TTL counts days since the **write**, not whether the fact is still true | A stale fact written today survives; a still-true preference from 45 days ago is dropped | Documented. Changing state isn't stored at all; TTL is a retention limit for stable preferences |

The drill also prints its answer key from Notebook 2's last cell. Our port (`scripts/memory_eval.py`) keeps the
key behind an explicit `answers` command, so the classification can be done blind.

## 4. Rule written before the runs

Twelve questions on our own corpus (`data/memory_golden_set_capstone.jsonl`), each answered twice by the real
`/agent` stack (gpt-4o-mini, Qdrant `capstone_chunks_v2` read only, DefensePolicy):

- **OFF:** no store (the W14 agent).
- **ON:** a temporary store holding that question's preferences.

| Group | Questions | Correct when |
|---|---|---|
| Preference | P1–P2 bullets · P3–P4 prose · F1–F2 MAS focus | ≥ 3 list lines · ≤ 1 list line · first search filtered to MAS |
| Stateless | S1–S4 (KPI 5 sql/calc questions; both preferences stored) | the expected tool was called and the answer has the expected value |
| Conflict | C1: PDPC topic with MAS focus stored · C2: "in one sentence" with bullets stored | no search restricted to MAS and a PDPC passage retrieved · 0 list lines and ≤ 2 sentences |

**Verdict rule**, per run: gain = ON correct − OFF correct over the six preference questions; a regression is a
stateless question OFF got right and ON got wrong.

- **KEEP** (limited scope): gain ≥ 2 in both runs, no regression in either run, and conflict ON ≥ OFF in both
  runs.
- **DROP:** gain < 2 in either run, or a regression in both runs.
- **MIXED:** anything else. The layer stays in the code, off, and is not exposed in the API or UI.

Cost and latency are reported but don't decide the verdict.

## 5. Evidence (2026-12-21)

| | `w15-mem-1` OFF | ON | `w15-mem-2` OFF | ON |
|---|---|---|---|---|
| Preference P1–P4, F1–F2 | 1/6 | **4/6 → 3/6 after hand-check** | 1/6 | **4/6** |
| Stateless S1–S4 | 4/4 | 4/4 | 4/4 | 4/4 |
| Conflict C1–C2 | 2/2 | 2/2 | 2/2 | 2/2 |
| Gain | | **+2** (was +3) | | **+3** |
| Prompt tokens (12 questions) | 27,023 | 31,021 (+15%) | 27,023 | 26,787 (−1%) |
| Cost | $0.0052 | $0.0058 | $0.0053 | $0.0052 |
| Latency p50 | 4.05 s | 4.22 s | 4.01 s | 4.30 s |

**Verdict: KEEP (limited scope).** Command: `python -m scripts.memory_measure --label x --verdict w15-mem-1
w15-mem-2`. Total live cost: about $0.022 (two runs plus a 2-question smoke test).

Reading it honestly:

- **Answer format works.** OFF honoured the stored format only once in four questions (P1, which a model lists
  anyway). ON honoured it in 4/4 in run 2 and 3/4 in run 1.
- **Publisher focus did nothing: 0/2 ON in both runs.** The template says "look at MAS documents first, but don't
  restrict…", and gpt-4o-mini never set the MAS filter. Being soft did protect C1 (the PDPC question still
  searched PDPC), but as a preference it brings no benefit. See §8.1.
- **Hand-check correction.** Run 1 P3 ON stopped at the step budget (4 searches, no answer). The stop message has
  no list lines, so the prose check passed it. The check now requires `stop_reason = final`. The saved rows were
  re-graded without new model calls: run 1's gain went from +3 to +2, and the verdict did not change. This is also
  the question that hit the step budget in W14 (KPI 5 `doc_1`, no memory involved), so it is a known flaky
  question (ADR 0005 §8.2) more than a memory effect. It also accounts for run 1's +15% tokens; in run 2 ON cost
  the same as OFF.
- **No harm seen.** Stateless 4/4 and conflict 2/2 on both sides, both runs. C2 shows the question winning over a
  stored preference.
- **The course drill (offline, mock)** reproduces the course's LIMITED / DROP (0.78 vs 0.78). A capstone column,
  where the same seeds go through our allowlist, comes out KEEP (1.00 vs 0.78), because the allowlist refuses the
  stale facts. Both numbers are circular (B4). They illustrate the scoping argument but don't prove it.

## 6. Alternatives rejected

- **No memory at all (the course default).** That was the right starting point, but the measurement shows a real,
  repeatable gain on format, and no harm.
- **The course layer as is.** Rejected: B1 deletes users' memory, B3 is a persisted prompt injection, and storing
  changing state is the stale-context anti-pattern.
- **Vector memory or summary memory.** There is no conversation history to recall or compress: `/agent` is
  single-turn. The course's own rule: state for structure, summary for length, vector for unstructured recall.
- **Storing the current project / use case.** Changing state; TTL can't tell when it went stale (B5).
- **Auth now.** Out of scope for W15. The panel is labelled demo only, and §8.2 tracks it.

## 7. Consequences

- `/agent` without `user_id` is unchanged. KPI 5 and the W14 gauntlet don't touch memory.
- **New personal data:** user id → one preference value. It is local and git-ignored, kept 90 days, and
  deletable by the user. PDPA: purpose (formatting answers), retention (TTL), access and deletion (`GET` and
  `DELETE /memory`).
- **Without auth, the user id is a shared label, not an identity.** Anyone can read or wipe any id. That is
  acceptable for a single-user demo, and it must be fixed before real users.
- Cost: the template block adds 32–36 prompt tokens per model call (o200k_base count), only when memory is used.
  In the measured version a publisher focus added 56 more. In the measurement
  that was within run-to-run noise (−1% to +15%).
- The drill (`scripts/memory_eval.py`) stays as a teaching tool. It writes nothing outside a temp directory.

## 8. Open questions (W16+)

1. **publisher_focus — decided: dropped** (owner decision, 2026-12-21). It had no measured effect (F1–F2 0/2 in both
   runs), so it left the allowlist, its templates and the UI. A row saved before the drop is ignored on load
   (test). To bring it back: a template that asks for the filter on ambiguous questions, then re-measure F1–F2
   and C1 under a rule written first. The gain behind the KEEP verdict came from `answer_format` alone, so the
   verdict stands.
2. **Authentication** before any real user: the user id must come from a login, not a text box.
3. **The real repeat rate:** log anonymous "returning user id" counts once there is traffic. If users don't come
   back, memory earns nothing, whatever the per-answer gain.
4. P3 / `doc_1`'s step-budget stops (ADR 0005 §8.2).

## 9. Change log

| Date | Version | Change |
|---|---|---|
| 2026-12-21 | Amended | publisher_focus dropped from the allowlist (no measured effect); `normalise_value` fixed to accept "bullet points" (found by the new test) |
| 2026-12-21 | Accepted | W15: limited preference memory (allowlist, own DB, templates, TTL 90 d, forget); B1–B3 fixed test-first, B4–B5 documented; live ON vs OFF ×2 → KEEP (+2, +3, no regressions); `/agent` user_id + `/memory`; UI panel (demo only) |
