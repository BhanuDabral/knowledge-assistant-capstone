# KPI Snapshot — Week 10 — Semantic cache + KB lifecycle (tombstones)

> Drafted by Claude Code from the run results — review and reword the analysis before relying on it.
> Numbers from `scripts/measure_wk10_cache.py` (console: `wk10-eval-console.txt`, every row:
> `wk10-cache-results.json`), `scripts/measure_retrieval.py` and `scripts/update_document.py`
> (console: `wk10-update-console.txt`). Decisions: ADR 0001 §16.

**Date:** 29/11/2026 · **Collection:** `capstone_chunks_v2` (5,230 live chunks) · **Stack (v10):** dense retrieval
(W8/W9 default, k = 3) + prompt v2 + gpt-4o-mini, with a **semantic cache in front** (SQLite `data/cache.db`, cosine
**0.95 + identifier guard**) · **Update flow:** embed new version → tombstone old (IsEmpty) → insert → clear cache

## Headline numbers (the Growth Guide's table)

20 golden questions through `rag_answer` (the `/ask_batched` path), one at a time. Cost = what the request paid
(question embedding always; the LLM call only on a miss). p95 = nearest rank (19th of 20).

| Metric | W9 (dense, no cache) | W10 cold | W10 warm | W10 paraphrases | Change vs cold |
|---|---|---|---|---|---|
| Precision@3 (hit@3, 18 answerable) | 15/18 | 15/18 | same answer | — | unchanged (also after the update + rollback) |
| Cost / query | $0.000164 | $0.000166 | **$0.0000004** | $0.000142 | warm **−99.8 %**, paraphrases −14 % |
| Latency p50 | 3.28 s¹ | 2.53 s | **0.24 s** | 2.28 s | warm **−90 %** |
| Latency p95 | 5.18 s¹ | 3.21 s | **0.30 s** | 3.12 s | warm −91 % |
| Grounded response rate | 9/18 (W8) | not re-judged | identical text² | not re-judged | unchanged by construction on exact hits |
| Cache hit rate | n/a | 0/20 | 20/20 | **3/20** | workload-dependent |
| False cache hits | n/a | — | 0 | 0/20 (and **0/8** near-miss pairs) | guard: 3/8 → 0/8 |
| Eval reproducibility | broken (no history) | — | — | — | **solved**: tombstones + `--history` / `--restore` |

¹ W9's figures come from the W9 eval run (`docs/kpi/wk9-snapshot.md`), a different day; compare W10 cold vs warm.
² Every warm answer was byte-identical to its cold answer (`warm_answers_identical: true`).

**The warm-pass saving (99.8 %) beats the deck's 60–70 % because a hit here costs only the question's embedding
(~$0.0000004): retrieval and the LLM are skipped.** But the warm pass re-asks identical text, so 100 % hits is
built in. The paraphrase pass is the honest workload estimate: at 0.95 only **3 of 20** rewordings hit, saving 14 %.
Real savings = (share of traffic that repeats a question almost word for word) × 99.8 %.

## The finding of the week: 0.95 is not safe on this corpus without a guard

The golden questions are all on different topics (closest two different questions: cosine 0.79), so they show no
false hits at any threshold down to 0.80. The danger is the W10 Day 1 case: the **same question with a different
identifier**. Eight such pairs from this corpus (`NEAR_MISS_PAIRS` in the script):

| Pair | Cosine | Hit at 0.95? | Identifier guard |
|---|---|---|---|
| Veritas Document **3A** vs **3C** assess? | 0.955 | **false hit** | blocks |
| MAS Notice **FSM-N05** vs **FSM-N06** require? | 0.958 | **false hit** | blocks |
| PDPC fines for data breaches **in 2026** vs **in 2025** | 0.968 | **false hit** | blocks |
| PDPA **Research** vs **Business Improvement** Exception consent | 0.860 | miss | passes |
| Agentic AI **four** dimensions vs GenAI **nine** dimensions | 0.837 | miss | passes |
| Key length for **long-term retention** vs **data in transit** | 0.825 | miss | passes |
| Default approval for **Read** vs **Bash** action | 0.821 | miss | passes |
| Maximum fine under the **PDPA** vs the **EU AI Act** | 0.674 | miss | passes |

Real paraphrases of the golden questions score **0.87–0.97** (median 0.92) against their originals, so they overlap
the false-hit pairs: **no threshold separates them**. Raising it to 0.97 removes the false hits and every paraphrase
hit. The identifier guard (a hit only if both questions carry the same digit-bearing identifiers: years, document
numbers, codes) does separate them: 3/8 → **0/8** false hits, and it blocked **none** of the 20 paraphrases (each kept
its identifiers, checked by hand).

| Threshold | Paraphrase hits | Near-miss false hits, no guard | … with guard |
|---|---|---|---|
| 0.85 | 20/20 | 4/8 | 1/8 |
| 0.90 | 16/20 | 3/8 | 0/8 |
| 0.92 | 10/20 | 3/8 | 0/8 |
| **0.95 (shipped)** | **3/20** | 3/8 | **0/8** |
| 0.97 | 0/20 | 0/8 | 0/8 |

0.90 + guard would hit 16/20 paraphrases with 0/8 false hits, but its margin over the closest words-only pair
(Research vs Business Improvement Exception, 0.86) is 0.04 on just 8 pairs. Decision (ADR 0001 §16): ship
**0.95 + guard**; revisit 0.90 in W11 with a larger near-miss set.

The Track A notebook's paraphrase demo did not reproduce either: "AC-1042 error meaning" vs "what is error code
AC-1042" scored 0.78, a miss even at 0.85 (Week 10 evidence deck). text-embedding-3-small scores short rewordings
lower than the deck assumes.

## Layer 2 — OpenAI prompt cache

| Prompt | Tokens | `cached_tokens` |
|---|---|---|
| k = 3 (the app) | 632 | **0**, both calls: below the 1,024-token minimum |
| k = 10 (probe), same question twice | 1,354 | 1,280 (also on the first call: the earlier run had sent the same prompt minutes before) |

The app's prompts average 666 tokens, so Layer 2 never fires in production. Even above 1,024 it would only help
**repeated questions**: the stable prefix (system prompt 108 tokens + tool schema + RAG instructions) is well under
1,024, and the retrieved passages after it change with the question. The 2nd caller of the same question is
already a Layer 1 hit. Not padding the prompt to reach 1,024: that costs more than it saves. The cached rate
($0.075 / M) is now in `src/pipeline/cost.py`, so if prompts grow past 1,024, the saving will appear in cost_usd.

## Layer 3 — embedding reuse

The question is embedded **once** per request; that vector serves the cache lookup and dense retrieval
(`naive_rag.embed_question`). A miss costs one embedding, as in W9: the cache adds no API call.
Lookup scan cost (NumPy, `data/cache.db`): **0.3 ms** at 20 entries, 6.5 ms at 1,000, 57 ms at 10,000.

## KB lifecycle (Core Step 2), on the real collection

| Check | Result |
|---|---|
| `IsNullCondition(deleted_at)` on `capstone_chunks_v2` (5,230 live chunks, none ever tombstoned) | **0 matches**: the silent bug |
| `IsEmptyCondition(deleted_at)` | 5,230 |
| `update_document.py` on *MAS Notice FSM-N05.pdf* | 12 tombstoned, 12 inserted, 4.4 s, $0.00002 |
| Re-run immediately (the guide expects 0 tombstoned) | **12** tombstoned: the chunks the first run inserted were live |
| Cached FSM-N05 answer before → after the re-run | hit (0.30 s) → cache cleared 1 → fresh answer (2.1 s) |
| `--restore` to the original version | the bulk-ingest ids 1615–1626 live again; 24 tombstoned copies kept |
| Dense hit@3 / hit@5 / MRR before, after update, after rollback | 15/18 · 17/18 · 0.778, all three times |

## In the app (`wk10-screenshots/`, API + Streamlit UI, 29/11/2026, cache cleared first)

| Screenshot | What it shows |
|---|---|
| `ui_1_cold.png` | First ask: answer + `Retrieved passages:` (full pipeline, ~2.5 s) |
| `ui_2_warm_repeat.png` | Same question: `Served from the semantic cache (similarity 1.000; first asked as …)`, same passages |
| `ui_3_paraphrase_hit.png` | A paraphrase of g016 served from the cache at 0.965 |
| `ui_4_guard_blocks_3c.png` | "Veritas Document 3C" after "3A" was cached: a fresh 3C answer. API log: `identifier guard blocked a 0.9546 match` (`api_log_cache_lines.txt`) |
| `api_metrics.png` | `/metrics`: 5,230 live chunks; cache entries, hits, threshold 0.95, guard on |

## Known risks

- **False hits on word-only differences.** The guard sees digits, not words ("Read" vs "Bash" action: 0.82 today,
  below 0.95). Monitor: sample N cache hits a week, replay through full RAG, compare (W11 harness).
- **Cached declines persist.** 3/20 cold answers declined (g019 and g020 correctly: unanswerable). A decline cached for an
  answerable question stays until the next document update clears the cache. No TTL yet.
- **Clear-on-update is all-or-nothing**: one document update empties the whole cache (fine at this scale).
- **Hybrid modes in a running API:** BM25 lives in the API process; after an update it still holds the old chunks
  until restart (dense, the default, is unaffected: the live filter runs in Qdrant).

## Interpretation

The W9 story was retrieval quality (no gain on this corpus). W10 is operations: on repeated questions the cache cuts
latency 10× and cost ~400×, with byte-identical answers. Tombstones make the KB history auditable and reversible
without changing retrieval. The cache's risk is quality, not cost: a wrong hit is a confident wrong answer, and
the course threshold alone would have served three on this corpus.
