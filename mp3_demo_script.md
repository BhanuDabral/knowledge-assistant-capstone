# MP3 demo — 2–3 minute recording script

> Drafted by Claude Code. Record it yourself: QuickTime → File → New Screen Recording, or Cmd+Shift+5.
> A reference run of the same questions is in `mp3_demo_transcript.txt`.

**Before recording:** resume the Qdrant Cloud cluster if it is suspended. Then:
```bash
cd mp3-grounded-qa && source .venv/bin/activate && source .env
python mp3_grounded_qa.py selftest      # quick check (needs no keys)
```
Make the terminal font large and clear the screen.

| Time | Do | Say (suggested) |
|---|---|---|
| 0:00–0:20 | Show the file list | "MP3 turns my Mini-RAG into a grounded assistant: it cites, it refuses when the documents don't cover a question, and I measure both." |
| 0:20–0:35 | `python mp3_grounded_qa.py selftest` | "The four functions (citations, citation validation, abstention, evaluation) pass offline, with no API key." |
| 0:35–1:05 | `python mp3_grounded_qa.py ask`, then type `What killed Julia Stoner?` | "Cited answer: a snake Roylott trained to climb the bell-rope, citing excerpt [4], *The Explanation*. With the starter's 500-character chunks and top-3, this exact question came back 'I don't know', because the explanation chunk ranked fourth." |
| 1:05–1:35 | `How did Holmes trace the goose from Henry Baker back to the woman who had sold it?` | "My multi-hop question: Alpha Inn → Breckinridge → Mrs Oakshott, two sections, cited [3][4]." |
| 1:35–1:55 | `Who is Professor Moriarty?` | "Moriarty isn't in these five stories. Note the top score: 0.47, above my 0.35 gate. The *model* refused, from the prompt." |
| 1:55–2:10 | `What is the boiling point of water in degrees Celsius?`, then an empty line to exit | "Out of domain: top score 0.14, so the *score gate* refused before any model call. That's why the latency is so low." |
| 2:10–2:40 | `cat mp3_eval.txt`, then `head -24 results/threshold_sweep.txt` | "Hit 1.0, grounded 1.0, abstention 1.0, hallucination 0. The sweep shows why 0.35: anything from 0.20 to 0.50 gives the same results; from 0.55 it starts refusing real questions. In-domain unknowns like Moriarty score as high as real questions, so the prompt has to catch them." |

**If an answer's wording differs from the transcript, that's expected:** 3 of 9 eval answers were worded
differently across runs even at temperature 0, while the citations stayed the same.
