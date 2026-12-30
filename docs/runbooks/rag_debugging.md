# Runbook — Debugging a wrong RAG answer

> Worked example: `docs/wk12-debug-trace.md` (g011).

**When:** a golden question fails, a user reports a wrong answer, or a KPI drops below its bar
(`EVAL_RUN=<label> python -m pytest eval -q`). Buckets: `docs/debugging/rag_failure_taxonomy.md`.

## 1. Reproduce
```bash
python scripts/trace_query.py --golden g011            # or: python scripts/trace_query.py "<the user's question>"
python scripts/trace_query.py --golden g011            # again: same retrieval? (it is deterministic)
```
`/ask` joins each passage with its neighbours (`PIPELINE_RAG_NEIGHBOURS`, default `1,2`). To repeat a run from before 30/12/2026,
put `PIPELINE_RAG_NEIGHBOURS=0,0` in front of the command.

Retrieval should repeat exactly. Answers vary in wording (default temperature); a failure that comes and goes is
generation noise or infra, not retrieval. A user report: add `--use-cache`: a cache hit changes everything (W10).

## 2. Narrow: read the whole trace
embed → cache → retrieve → rerank → prompt → generate. For a golden question the retrieve stage marks each chunk
`relevant` (expected document AND page) and prints page hit@k; generate shows what was cited.

## 3. Isolate: the FIRST stage whose output is wrong
| If… | the bucket is… |
|---|---|
| `cache: HIT` for a different question | infra (stale cache) |
| no relevant chunk, or the answer text is in a chunk ranked just below k | retrieval |
| `has_grounding_instruction: false` / wrong system prompt | prompt |
| relevant chunks present, answer adds or distorts facts | generation |
| `generate ✗` timeout / API error | infra |

To check where the answer text actually is (step 3 in g011):
```bash
python -c "import asyncio; from dotenv import load_dotenv; load_dotenv('.env'); \
from src.pipeline.settings import Settings; from src.rag.qdrant_store import open_index; \
from src.rag.naive_rag import embed_question; s=Settings(); i=open_index(str(s.rag_index)); \
q='<question>'; v,_=asyncio.run(embed_question(q,i,s)); \
[print(r, h['chunk_id'], h['score']) for r,h in enumerate(i.search(v,10),1) if '<key phrase>' in h['text'].lower()]"
```

## 4. Fix: the smallest change, ONE thing
Write the adoption rule BEFORE measuring (what must improve, what must not regress, the cost limit). Try the fix on
the failing question first (`--k 5`, a prompt change, …), then on the whole golden set. Retrieval changes trade
off: a larger k adds recall and prompt tokens and lowers context precision; smaller chunks can split evidence.

## 5. Verify: the whole eval, not the one question
```bash
PIPELINE_RAG_K=5 .venv/bin/python scripts/run_ragas_eval.py rows --label wk12-k5-1
../.venvs/ragas-eval/bin/python scripts/run_ragas_eval.py score --label wk12-k5-1
PIPELINE_RAG_K=5 .venv/bin/python scripts/run_ragas_eval.py report --label wk12-k5-1
EVAL_RUN=wk12-k5-1 .venv/bin/python -m pytest eval -q          # against the current bars
```
Two runs for a decision (noise). Adopt only if the rule holds; if a metric's definition changed (e.g. k changes the
precision denominator), re-baseline the bars (`compare --labels … --answerable --write`) and say so in the ADR.
Log the change in the snapshot; a diagnosis without a fix still goes in the write-up.
