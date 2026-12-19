# MP3 Reflection

**Corpus:** the five Sherlock Holmes summaries shipped with MP3 (no substitution). **Stack:** OpenAI
`text-embedding-3-small` + `gpt-4o-mini` (temperature 0), Qdrant collection `mp3_sherlock`.
**Final settings:** 800-character section-bounded chunks (59), top-k 5, `RETRIEVAL_THRESHOLD` 0.35.
**Result** (`mp3_eval.txt`, 4 predefined answerable + 2 predefined abstain + my 3): hit rate 1.0,
grounded 1.0, abstention accuracy 1.0, hallucination rate 0.0. The table was identical in three runs.

## Grounding & abstention

**Correct abstentions came from two different layers.** The out-of-domain question ("boiling point of water")
had a top score of 0.144, so the score gate refused it before any model call. Moriarty
(0.482) and my own Hound of the Baskervilles question (0.543) passed the gate. The *prompt* refused them: the
model replied "I don't know based on the provided documents" because no excerpt mentioned them. Over the eval
set plus a 10-question probe set (`data/threshold_probe.jsonl`) the assistant never answered any of the
8 should-abstain questions.

**It refused things it could have answered, before I fixed retrieval.** With the starter pipeline
(500-character chunks, top-3), "What killed Julia Stoner?" came back "I don't know" at a top score of 0.509,
well above the 0.30 threshold. So the threshold was not the cause. The *Explanation* chunk ("the snake had
bitten her as she lay in bed") ranked 4th, behind three chunks about her death. The baseline eval
(`results/eval_details_baseline_starter_t0.30.json`) had grounded rate **0.50**:
- q2 (Julia) was refused.
- q1 was counted as an abstention because the answer said "Spaulding … his real identity is not provided …
  I don't know". The *Identity of the Assistant* chunk ranked 8th.

`experiments/compare_retrieval.py` measured, for 11 hand-labelled answerable questions, whether the section
holding the answer reached the top-k. Results: starter 7/11 at k=3; 800-character chunks at k=5 got 11/11. Reading
the retrieved excerpts also exposed a starter chunker bug: after a section header, the "overlap" glued the
*previous* section's last 80 characters onto the new section, cut mid-word (*The Mysterious Engagement* began
"ne for Sherlock Holmes, took Hatherley…"). After both fixes the grounded rate
went from 0.50 to **1.00** with the threshold unchanged.

**Threshold: 0.35.** In my tested sets, out-of-domain questions top out at **0.201**; the lowest answerable question ("What killed
Julia Stoner?") scores **0.514**. The tested thresholds above 0.201 and below 0.514 give identical end-to-end metrics on both question sets,
so I put it in the middle of the gap, leaving about 0.15 margin each side. Moving 0.30 → 0.35 did not fix a
failure; 0.30 also sat in that band. I could not push it higher to make the gate catch Moriarty (0.473–0.482).
That needs about 0.50, which leaves 0.014 margin on the Julia question. At 0.55 the probe set's grounded rate
falls to 0.4.

## Citations

**No invented markers.** Across the 61 live answers saved in `results/`, plus every `ask` run,
`validate_citations` found **0** out-of-range markers. I used at most five excerpts,
clearly numbered `[1]`–`[5]`, temperature 0, and a prompt requesting a citation after each claim. These
choices may have helped, but my runs do not establish which caused the result or guarantee valid citations. The catch is
shown only by the synthetic `[3]` in `selftest`. I widened the regex to read grouped markers such as `[1, 2]`.
The starter's `\[(\d+)\]` would skip those, so a grouped citation would count as "no citation" and a fake number
inside it would go unseen. The model never produced that format in my runs.

**A cited chunk that did not support the claim, and nothing caught it.** In the baseline run, q4 answered
that the press was "secretly being used to compress fuller's earth … [2]". Excerpt [2] says that is what
Colonel Stark *claimed*: the model turned the cover story into the secret. The real use (counterfeit
half-crowns) was in the *Coining Operation* chunk, which was not retrieved. `validate_citations` passed it
(the marker is in range), and `evaluate` scored it **grounded ✓** (right story, valid marker). It is a wrong
answer with a valid citation. It went away only when the Coining Operation chunk entered the top 5.

**Citations are per answer, not per claim.** The model tends to put one cluster at the end: in q5 of the
final eval, three sentences share a single `[3]`, so a reader cannot tell which claim it backs.

## What I learned from my eval table

On these 9 questions, the table reports that the assistant retrieves the expected story for all 6 answerable
questions, answers them with valid citations, and refuses all 3 should-abstain questions. The 0.0 hallucination
rate only covers the 3 should-abstain questions; it says nothing about wrong claims in answers. The baseline
q4 error (wrong, yet scored grounded) shows what these checks can miss. The table has also hit its ceiling, so it cannot distinguish further
improvements on this set. I see three limitations:

- **Retrieval hit rate is the weakest measure.** It checks the *story*, not the section. It read 1.0 at
  baseline while half the answers failed. With five stories and top-5 it is almost always 1.0.
- **Grounded rate checks citations, not correctness** (the q4 case above).
- **Abstention accuracy 1.0 relies on the prompt.** The gate alone refuses only 0.33 of the eval set's
  should-abstain questions (0.2 on the probe set) at 0.35. One instruction-following slip on an in-domain
  question would be a hallucination.

What I'd change: replace story-level hit with section-level hit against labelled gold sections (the measure in
`compare_retrieval.py`). Add a correctness check, either `expected_facts` coverage or a judge that compares the
answer with the *passages*. Grow the set with many more in-domain near-misses ("How did Holmes meet Watson?").
Ask for per-sentence citations.

## One surprise

- **"How did Sherlock Holmes first meet Doctor Watson?" scored 0.637**, higher than 7 of the 11 answerable
  questions, yet the corpus never covers it. Cosine similarity measures *topic*, not *answerability*: any
  question full of Holmes, Watson and Baker Street looks relevant. I had assumed the score gate would be the
  main defence against hallucination; on this corpus the prompt is.

## Threshold tuning (Step 7)

`python mp3_grounded_qa.py sweep` generates each answer once with the gate off, then applies the gate at
13 thresholds, so only the threshold varies between rows (full output: `results/threshold_sweep.txt`). Columns:
- **hit:** retrieval hit rate
- **grounded:** grounded & cited rate
- **false-abst:** share of answerable questions refused
- **abst-acc / halluc:** abstention accuracy and hallucination rate, end to end
- **gate-only:** share of should-abstain questions the score gate alone refuses

| threshold | hit | grounded | false-abst | abst-acc | halluc | gate-only | probe: grounded | probe: gate-only |
|---|---|---|---|---|---|---|---|---|
| 0.10 | 1.0 | 1.0 | 0.0 | 1.0 | 0.0 | 0.00 | 1.0 | 0.0 |
| 0.20 – 0.45 | 1.0 | 1.0 | 0.0 | 1.0 | 0.0 | 0.33 | 1.0 | 0.0 – 0.2 |
| **0.35 (chosen)** | 1.0 | 1.0 | 0.0 | 1.0 | 0.0 | 0.33 | 1.0 | 0.2 |
| 0.50 | 1.0 | 1.0 | 0.0 | 1.0 | 0.0 | 0.67 | 1.0 | 0.6 |
| 0.55 | 1.0 | 1.0 | 0.0 | 1.0 | 0.0 | 1.00 | **0.4** | 0.6 |
| 0.60 | 1.0 | 0.67 | 0.33 | 1.0 | 0.0 | 1.00 | 0.2 | 0.8 |
| 0.70 | 1.0 | 0.17 | 0.83 | 1.0 | 0.0 | 1.00 | 0.0 | 1.0 |

**On these tested sets, 0.25–0.50 makes the gate reject both out-of-domain questions (boiling point 0.144, capital of France 0.201) without losing any answerable question; I chose 0.35.** Raising it buys *gate* refusals of in-domain unanswerables (no
model call, no reliance on the prompt), but the cost is false refusals of real questions. On the probe set that
starts at 0.55; on the eval set at 0.60. The hit rate column never moves, because `retrieved_sources` is
recorded before the gate. So the trade-off shows up as **grounded rate and false-abstention rate**, not hit rate.

## Changes to the provided pipeline

1. Chunker overlap no longer crosses a section header (bug above). Chunk size 500 → 800, top-k 3 → 5, both
   chosen by `experiments/compare_retrieval.py` with the rule fixed before running.
2. `qdrant.search` / `recreate_collection` → `query_points` / `create_collection`. `search` was removed in
   qdrant-client 1.16, which is why `requirements.txt` pins `<1.16`.
3. `answer()` records `abstain_reason` (`score_gate` or `model`), so `ask` no longer labels a model refusal
   "no supporting excerpt". `eval` saves per-question details to `results/`.
