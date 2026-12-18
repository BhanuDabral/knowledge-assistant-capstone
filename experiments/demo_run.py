"""Replay the demo questions through the same answer() + printer that `ask` uses,
echoing each question (piped stdin is not echoed by `ask`). Output → mp3_demo_transcript.txt.

    source .env && python experiments/demo_run.py > mp3_demo_transcript.txt
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mp3_grounded_qa as m  # noqa: E402

DEMO = [
    "What killed Julia Stoner?",                                                        # cited answer (brief)
    "How did Holmes trace the goose from Henry Baker back to the woman who had sold it?",  # multi-hop, cited
    "Who is Professor Moriarty?",                                                       # in-domain: model refuses
    "What is the boiling point of water in degrees Celsius?",                           # out-of-domain: score gate refuses
]

if __name__ == "__main__":
    m._require_clients()
    print(f"Grounded Q&A over the Sherlock corpus · top-k {m.TOP_K} · RETRIEVAL_THRESHOLD {m.RETRIEVAL_THRESHOLD}\n")
    for q in DEMO:
        print(f"? {q}")
        m._print_result(m.answer(q))
