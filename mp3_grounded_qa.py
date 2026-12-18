"""MP3 · Grounded Q&A — A Cited Document Assistant
==================================================

The load → chunk → embed → store → retrieve → answer pipeline is PROVIDED and
working (it's the MP2 loop). Your job is the three things that make it
*trustworthy*. Fill in the FOUR functions marked TODO:

    format_context     (citations)   validate_citations (citations)
    should_abstain     (abstention)  evaluate           (evaluation)

Everything else — the pipeline, the prompt, `answer()`, the table renderer, the
CLI — is done for you. Once your four functions are in, `answer()` and `eval`
will work end to end.

Check your work offline (no API key needed):
    python mp3_grounded_qa.py selftest      # goes green once your 4 functions are correct

Under the hood this is the MP2 Mini-RAG pipeline extended into a *trustworthy*
assistant:

  1. CITATIONS  — the answer cites each claim inline with [n], and every [n]
                  is validated against an actually-retrieved chunk.
  2. ABSTENTION — when retrieval finds no supporting chunk, the assistant says
                  "I don't know based on the provided documents" instead of
                  guessing.
  3. EVALUATION — a small harness measures retrieval hit rate, grounded rate,
                  and abstention accuracy over a question set, and prints a
                  table (this is the graded artifact).

The load → chunk → embed → store → retrieve loop is carried from MP2. The three
capabilities above are the MP3 additions.

Run:
    pip install -r requirements.txt
    source .env
    python mp3_grounded_qa.py ingest      # build the collection (once)
    python mp3_grounded_qa.py ask         # interactive Q&A with citations + abstention
    python mp3_grounded_qa.py eval        # the retrieval-quality evaluation table
    python mp3_grounded_qa.py sweep       # Step 7: threshold sweep table (eval + probe sets)
    python mp3_grounded_qa.py selftest    # OFFLINE checks of the new logic (no keys)
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Callable

# ─── Configuration ──────────────────────────────────────────────────────

CORPUS_DIR         = Path(__file__).parent / "corpus"
DATA_DIR           = Path(__file__).parent / "data"
RESULTS_DIR        = Path(__file__).parent / "results"
COLLECTION_NAME    = "mp3_sherlock"
EMBEDDING_MODEL    = "text-embedding-3-small"
EMBEDDING_DIM      = 1536
CHAT_MODEL         = "gpt-4o-mini"
TARGET_CHUNK_SIZE  = 800    # characters (starter: 500; see results/retrieval_config_compare.txt)
CHUNK_OVERLAP      = 80     # characters
TOP_K              = int(os.environ.get("TOP_K", "5"))   # chunks per question (starter: 3; answer sections ranked 4th-5th)
# Abstain if the top chunk's cosine score is below this. Tuned in Step 7
# (results/threshold_sweep.txt): out-of-domain questions top out at 0.20 and the
# lowest answerable question scores 0.514, so every value in 0.20-0.50 gives the
# same results; 0.35 sits mid-gap with ~0.15 margin each side. In-domain questions
# the corpus cannot answer (Moriarty 0.48, Hound 0.54, "how did Holmes meet
# Watson" 0.64) overlap the answerable range, so no threshold can refuse them
# without refusing real questions: the prompt is the defence there. Raising to
# 0.50 would gate Moriarty but leaves 0.014 margin on "What killed Julia Stoner?";
# 0.55+ starts refusing answerable questions.
RETRIEVAL_THRESHOLD = float(os.environ.get("RETRIEVAL_THRESHOLD", "0.35"))

ABSTAIN_MESSAGE = "I don't know based on the provided documents."

# ─── Clients (guarded so the pure logic + selftest import with no creds) ──
# The pipeline commands (ingest/ask/eval) need real credentials; the pure
# citation/abstention/eval logic and `selftest` do not.
try:
    from openai import OpenAI
    from qdrant_client import QdrantClient
    from qdrant_client.models import Distance, PointStruct, VectorParams
    oai = OpenAI()
    qdrant = QdrantClient(url=os.environ["QDRANT_URL"], api_key=os.environ.get("QDRANT_API_KEY"),
                          timeout=int(os.environ.get("QDRANT_TIMEOUT", "30")))
except Exception:
    oai = qdrant = None


def _require_clients() -> None:
    if oai is None or qdrant is None:
        sys.exit("This command needs OPENAI_API_KEY and QDRANT_URL set. "
                 "Run `source .env` first. (The `selftest` command needs neither.)")


# ─── Pipeline (carried from MP2) ────────────────────────────────────────

def load_corpus(corpus_dir: Path) -> list[dict[str, Any]]:
    """Read every .txt file in the corpus directory (pure — no network)."""
    docs = []
    for path in sorted(corpus_dir.glob("*.txt")):
        text = path.read_text(encoding="utf-8").strip()
        title = next((ln.strip() for ln in text.splitlines() if ln.strip()), path.stem)
        docs.append({"source": path.name, "title": title, "text": text})
    return docs


def _is_header(line: str) -> bool:
    """Heuristic: short lines with no terminal punctuation are section headers."""
    s = line.strip()
    return 0 < len(s) < 60 and not s.endswith((".", "!", "?", ":", ",", ";"))


def chunk_document(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Paragraph-aware chunking with heuristic section-header tracking (pure)."""
    chunks: list[dict[str, Any]] = []
    section = doc["title"]
    buf = ""

    def flush():
        nonlocal buf
        if buf.strip():
            chunks.append({"source": doc["source"], "title": doc["title"],
                           "section": section, "text": buf.strip()})
        buf = ""

    for para in doc["text"].split("\n\n"):
        para = para.strip()
        if not para:
            continue
        if _is_header(para):
            flush()
            section = para
            continue
        if buf.strip() and len(buf) + len(para) + 1 > TARGET_CHUNK_SIZE:
            # Carry a little overlap, but only inside the same section. The starter
            # carried it after a header too, which glued the previous section's tail
            # (cut mid-word) onto the new section's first chunk. Start on a word.
            tail = buf.strip()[-CHUNK_OVERLAP:] if CHUNK_OVERLAP else ""
            tail = tail[tail.find(" ") + 1:] if " " in tail else tail
            flush()
            buf = tail + " " if tail else ""
        buf += para + " "
    flush()
    return chunks


def embed_texts(texts: list[str]) -> list[list[float]]:
    resp = oai.embeddings.create(model=EMBEDDING_MODEL, input=texts)
    return [d.embedding for d in resp.data]


def setup_collection() -> None:
    # recreate_collection() is deprecated: drop-if-exists + create does the same.
    if qdrant.collection_exists(COLLECTION_NAME):
        qdrant.delete_collection(COLLECTION_NAME)
    qdrant.create_collection(
        collection_name=COLLECTION_NAME,
        vectors_config=VectorParams(size=EMBEDDING_DIM, distance=Distance.COSINE),
    )


def ingest_chunks(chunks: list[dict[str, Any]]) -> None:
    vectors = embed_texts([c["text"] for c in chunks])
    points = [PointStruct(id=str(uuid.uuid4()), vector=v, payload=c)
              for c, v in zip(chunks, vectors)]
    qdrant.upsert(collection_name=COLLECTION_NAME, points=points)


def retrieve(query: str, k: int | None = None) -> list[dict[str, Any]]:
    qvec = embed_texts([query])[0]
    k = k or TOP_K
    # query_points() replaces search(), which qdrant-client removed in 1.16.
    hits = qdrant.query_points(collection_name=COLLECTION_NAME, query=qvec, limit=k,
                               with_payload=True).points
    out = []
    for h in hits:
        chunk = dict(h.payload)
        chunk["score"] = round(float(h.score), 3)
        out.append(chunk)
    return out


# ─── NEW 1 · Citations ──────────────────────────────────────────────────

# One bracket holding one number or a comma-separated list: [2], [1, 3], [1,2,3].
_CITATION_RE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")

def format_context(chunks: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """Number the retrieved chunks [1..n] for the prompt and return a parallel
    source map the answer's [n] markers can be validated against."""
    # Numbering starts at 1 because that is what the model is told to cite;
    # sources[i] always describes the excerpt labelled [i + 1].
    blocks: list[str] = []
    sources: list[dict[str, Any]] = []
    for n, c in enumerate(chunks, start=1):
        title = c.get("title") or c.get("source", "unknown")
        section = c.get("section") or title
        blocks.append(f'[{n}] (from "{title}" — {section})\n{c.get("text", "").strip()}')
        sources.append({"n": n, "source": c.get("source"), "title": title,
                        "section": section, "score": c.get("score", 0.0)})
    return "\n\n".join(blocks), sources


def validate_citations(answer_text: str, n_sources: int) -> dict[str, Any]:
    """Parse [n] markers from the answer and check each maps to a real source.
    A fabricated citation (a number with no matching source) is the tell we
    care about."""
    # Matches [3] and also grouped markers such as [1, 2] or [1,3], which the
    # plain \[(\d+)\] pattern would silently skip (a grouped citation would then
    # count as "no citation" and a fabricated number inside it would go unseen).
    numbers: list[int] = []
    for group in _CITATION_RE.findall(answer_text or ""):
        numbers.extend(int(x) for x in re.findall(r"\d+", group))
    unique = sorted(set(numbers))              # a source cited twice counts once
    used = [n for n in unique if 1 <= n <= n_sources]
    invalid = [n for n in unique if not 1 <= n <= n_sources]
    return {"used": used, "invalid": invalid, "has_citation": bool(used)}


# ─── NEW 2 · Abstention ─────────────────────────────────────────────────

def should_abstain(chunks: list[dict[str, Any]], threshold: float = RETRIEVAL_THRESHOLD) -> bool:
    """Abstain when there is no sufficiently-relevant chunk to ground an answer."""
    # Use max(), not chunks[0]: the gate must not depend on the caller passing
    # chunks already sorted by score. A chunk without a score counts as 0.
    if not chunks:
        return True
    top = max(float(c.get("score") or 0.0) for c in chunks)
    return top < threshold


SYSTEM_PROMPT = """You answer questions about a small collection of Sherlock Holmes stories.
Use ONLY the numbered excerpts provided below. After each claim, cite the excerpt it
came from using its number in square brackets, e.g. [1]. If the excerpts do not contain
the answer, reply with exactly: "I don't know based on the provided documents." Do not
use any outside knowledge."""


def answer(question: str, k: int | None = None, threshold: float = RETRIEVAL_THRESHOLD) -> dict[str, Any]:
    """Retrieve → (abstain?) → cite-formatted generation → validate citations."""
    t0 = time.time()
    chunks = retrieve(question, k=k or TOP_K)
    retrieved_sources = [{"source": c["source"], "section": c.get("section"),
                          "score": c.get("score", 0.0)} for c in chunks]

    if should_abstain(chunks, threshold):
        return {"question": question, "answer": ABSTAIN_MESSAGE, "citations": [],
                "retrieved_sources": retrieved_sources, "abstained": True,
                "abstain_reason": "score_gate", "threshold": threshold,
                "citation_check": {"used": [], "invalid": [], "has_citation": False},
                "latency_ms": int((time.time() - t0) * 1000)}

    context, sources = format_context(chunks)
    resp = oai.chat.completions.create(
        model=CHAT_MODEL, temperature=0,
        messages=[{"role": "system", "content": SYSTEM_PROMPT},
                  {"role": "user", "content": f"Excerpts:\n{context}\n\nQuestion: {question}"}],
    )
    text = resp.choices[0].message.content.strip()

    # A model can ignore instructions and abstain in prose — respect that.
    if ABSTAIN_MESSAGE.lower() in text.lower():
        return {"question": question, "answer": ABSTAIN_MESSAGE, "citations": [],
                "retrieved_sources": retrieved_sources, "abstained": True,
                "abstain_reason": "model", "raw_answer": text, "context": context,
                "threshold": threshold,
                "citation_check": {"used": [], "invalid": [], "has_citation": False},
                "latency_ms": int((time.time() - t0) * 1000)}

    check = validate_citations(text, len(sources))
    cited = [s for s in sources if s["n"] in check["used"]]
    return {"question": question, "answer": text, "citations": cited,
            "retrieved_sources": retrieved_sources, "abstained": False,
            "abstain_reason": None, "context": context, "threshold": threshold,
            "citation_check": check, "latency_ms": int((time.time() - t0) * 1000)}


# ─── NEW 3 · Evaluation harness ─────────────────────────────────────────

def evaluate(questions: list[dict[str, Any]],
             answer_fn: Callable[[str], dict[str, Any]]) -> dict[str, Any]:
    """Score an assistant over a question set. Each question is either
    answerable (has `expected_source`) or a should-abstain question
    (`should_abstain: true` or `expected_source: null`).

    Metrics (demonstrating grounded-response and hallucination KPIs):
      - retrieval hit rate    : answerable Qs whose expected source is in top-K
      - grounded & cited rate  : answerable Qs answered, citing the right source, no bad [n]
      - abstention accuracy    : should-abstain Qs the assistant correctly refused
      - hallucination rate     : should-abstain Qs the assistant answered anyway
    """
    rows = []
    hits = grounded_n = n_answerable = 0          # answerable-question counters
    abst_ok = hallucinated = n_abstain = 0         # should-abstain-question counters

    for i, q in enumerate(questions, start=1):
        r = answer_fn(q["question"])
        check = r.get("citation_check") or {}
        retrieved = {s.get("source") for s in r.get("retrieved_sources", [])}
        scores = [float(s.get("score") or 0.0) for s in r.get("retrieved_sources", [])]
        row = {"id": q.get("id", f"q{i}"), "abstained": bool(r.get("abstained")),
               "top_score": round(max(scores), 3) if scores else None}

        if _is_should_abstain(q):
            n_abstain += 1
            ok = row["abstained"]                 # correct refusal
            abst_ok += ok
            hallucinated += not ok                # answered something it should not have
            row.update(type="abstain", hit="-", grounded="-", ok=ok)
        else:
            n_answerable += 1
            expected = q["expected_source"]
            hit = expected in retrieved
            cited = {c.get("source") for c in r.get("citations", [])}
            grounded = (not row["abstained"]
                        and bool(check.get("has_citation"))
                        and not check.get("invalid")
                        and expected in cited)
            hits += hit
            grounded_n += grounded
            row.update(type="answer", hit=hit, grounded=grounded, ok=grounded)
        rows.append(row)

    def rate(num: int, den: int) -> float | None:
        # None (shown as "None") rather than a misleading 0.0 when a set is empty.
        return round(num / den, 2) if den else None

    return {"rows": rows, "summary": {
        "n_answerable": n_answerable, "n_abstain": n_abstain,
        "retrieval_hit_rate": rate(hits, n_answerable),
        "grounded_rate": rate(grounded_n, n_answerable),
        "abstention_accuracy": rate(abst_ok, n_abstain),
        "hallucination_rate": rate(hallucinated, n_abstain)}}


def _is_should_abstain(q: dict[str, Any]) -> bool:
    """A question should be refused if flagged, or if it names no expected source."""
    return bool(q.get("should_abstain")) or q.get("expected_source") in (None, "", "ABSTAIN")


def format_eval_table(result: dict[str, Any]) -> str:
    """Render the evaluation as the submittable table."""
    def cell(v):
        return {True: "✓", False: "✗"}.get(v, str(v))

    lines = ["", "  id                              type     hit   abstained  grounded  ok",
             "  " + "-" * 74]
    for r in result["rows"]:
        lines.append(f"  {r['id']:<31} {r['type']:<8} {cell(r['hit']):<5} "
                     f"{cell(r['abstained']):<10} {cell(r['grounded']):<9} {cell(r['ok'])}")
    s = result["summary"]
    lines += [
        "  " + "-" * 74, "",
        f"  Retrieval hit rate    : {s['retrieval_hit_rate']}   "
        f"({s['n_answerable']} answerable questions)",
        f"  Grounded & cited rate : {s['grounded_rate']}   (KPI: grounded response rate)",
        f"  Abstention accuracy   : {s['abstention_accuracy']}   "
        f"({s['n_abstain']} should-abstain questions)",
        f"  Hallucination rate    : {s['hallucination_rate']}   (KPI: hallucination rate)",
        "",
    ]
    return "\n".join(lines)


# ─── Commands ───────────────────────────────────────────────────────────

def cmd_ingest() -> None:
    _require_clients()
    print("→ Loading corpus…")
    docs = load_corpus(CORPUS_DIR)
    all_chunks: list[dict[str, Any]] = []
    for doc in docs:
        cs = chunk_document(doc)
        all_chunks.extend(cs)
        print(f"  {doc['source']}: {len(cs)} chunks")
    print(f"→ {len(all_chunks)} chunks · setting up collection · ingesting…")
    setup_collection()
    ingest_chunks(all_chunks)
    print("✓ Done. Try: python mp3_grounded_qa.py ask")


def _print_result(r: dict[str, Any]) -> None:
    print(f"\n{r['answer']}\n")
    scores = [s["score"] for s in r.get("retrieved_sources", [])]
    top = max(scores) if scores else None
    if r["abstained"]:
        if r.get("abstain_reason") == "model":
            print("  (abstained by the model — excerpts passed the score gate but did not contain the answer)")
        else:
            print("  (abstained by the score gate — no excerpt scored high enough)")
    else:
        print("  Sources:")
        for c in r["citations"]:
            print(f"    [{c['n']}] {c['title']} — {c['section']}  (score {c['score']})")
        if r["citation_check"]["invalid"]:
            print(f"  ⚠ fabricated citation(s): {r['citation_check']['invalid']}")
    print(f"  Top retrieval score: {top}  (threshold {r.get('threshold', RETRIEVAL_THRESHOLD)})")
    print(f"  Latency: {r['latency_ms']}ms\n")


def cmd_ask() -> None:
    _require_clients()
    print("Grounded Q&A over the Sherlock corpus. Empty line to exit.\n")
    while True:
        try:
            q = input("? ").strip()
        except (EOFError, KeyboardInterrupt):
            print(); return
        if not q:
            return
        _print_result(answer(q))


def load_questions() -> list[dict[str, Any]]:
    """Predefined questions, plus the learner's own once the templates are replaced."""
    path = DATA_DIR / "predefined_questions.jsonl"
    questions = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
    learner = DATA_DIR / "learner_questions.jsonl"
    if learner.exists():
        extra = [json.loads(l) for l in learner.read_text().splitlines() if l.strip()]
        if extra and not str(extra[0]["question"]).startswith("Replace this"):
            questions += extra
    return questions


def cmd_eval() -> None:
    _require_clients()
    questions = load_questions()
    records: list[dict[str, Any]] = []

    def recording_answer(q: str) -> dict[str, Any]:
        r = answer(q)
        records.append(r)
        return r

    result = evaluate(questions, recording_answer)
    print(f"MP3 evaluation · {CHAT_MODEL} + {EMBEDDING_MODEL} · Qdrant '{COLLECTION_NAME}' · "
          f"top-k {TOP_K} · RETRIEVAL_THRESHOLD {RETRIEVAL_THRESHOLD}")
    print(format_eval_table(result))
    # Full per-question record (answer text, excerpts, scores) for hand-checking citations.
    RESULTS_DIR.mkdir(exist_ok=True)
    label = os.environ.get("EVAL_LABEL", f"t{RETRIEVAL_THRESHOLD:.2f}")
    out = RESULTS_DIR / f"eval_details_{label}.json"
    out.write_text(json.dumps({"threshold": RETRIEVAL_THRESHOLD, "top_k": TOP_K,
                               "summary": result["summary"], "rows": result["rows"],
                               "answers": records}, indent=2, ensure_ascii=False))
    print(f"  (details: {out.relative_to(Path(__file__).parent)})", file=sys.stderr)


# ─── Step 7 · Threshold sweep ───────────────────────────────────────────

SWEEP_THRESHOLDS = [0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70]


def _top_score(r: dict[str, Any]) -> float:
    scores = [float(s.get("score") or 0.0) for s in r.get("retrieved_sources", [])]
    return max(scores) if scores else 0.0


def gate_result(r: dict[str, Any], threshold: float) -> dict[str, Any]:
    """What answer() would have returned at `threshold`, given an ungated result.

    The gate only looks at the top retrieval score, and generation does not depend
    on the threshold, so one generation per question serves every threshold. This
    keeps the sweep cheap and makes threshold the only thing that varies (no
    run-to-run LLM noise between rows)."""
    if _top_score(r) >= threshold:
        return r
    return {**r, "answer": ABSTAIN_MESSAGE, "citations": [], "abstained": True,
            "abstain_reason": "score_gate", "threshold": threshold,
            "citation_check": {"used": [], "invalid": [], "has_citation": False}}


def sweep_thresholds(questions: list[dict[str, Any]], ungated: dict[str, dict[str, Any]],
                     thresholds: list[float]) -> list[dict[str, Any]]:
    """Re-score the same answers at each threshold (pure: no network)."""
    rows = []
    for t in thresholds:
        res = evaluate(questions, lambda q: gate_result(ungated[q], t))
        s = res["summary"]
        ans = [r for r in res["rows"] if r["type"] == "answer"]
        abst = [q for q in questions if _is_should_abstain(q)]
        gate_only = sum(_top_score(ungated[q["question"]]) < t for q in abst)
        rows.append({"threshold": t, **s,
                     "false_abstention_rate": round(sum(r["abstained"] for r in ans) / len(ans), 2) if ans else None,
                     "gate_only_abstention": round(gate_only / len(abst), 2) if abst else None})
    return rows


def _score_strip(questions: list[dict[str, Any]], ungated: dict[str, dict[str, Any]],
                 lo: float = 0.0, hi: float = 0.8, width: int = 64) -> list[str]:
    """ASCII number line of top scores: A = answerable, X = should-abstain."""
    line = [" "] * (width + 1)
    for q in questions:
        pos = round((min(max(_top_score(ungated[q["question"]]), lo), hi) - lo) / (hi - lo) * width)
        mark = "X" if _is_should_abstain(q) else "A"
        line[pos] = "*" if line[pos] not in (" ", mark) else mark   # * = both kinds at one spot
    axis = "".join("|" if i % 8 == 0 else "-" for i in range(width + 1))
    labels = "".join(f"{lo + (hi - lo) * i / width:<8.1f}" for i in range(0, width + 1, 8))
    return ["  " + "".join(line), "  " + axis, "  " + labels]


def _format_sweep(title: str, questions: list[dict[str, Any]], ungated: dict[str, dict[str, Any]],
                  rows: list[dict[str, Any]]) -> list[str]:
    out = [title, "", "  thresh  hit   grounded  false-abst  abst-acc  halluc  gate-only-abst",
           "  " + "-" * 66]
    for r in rows:
        mark = "  ◀ chosen" if abs(r["threshold"] - RETRIEVAL_THRESHOLD) < 1e-9 else ""
        out.append(f"  {r['threshold']:<6.2f}  {r['retrieval_hit_rate']!s:<5} {r['grounded_rate']!s:<9} "
                   f"{r['false_abstention_rate']!s:<11} {r['abstention_accuracy']!s:<9} "
                   f"{r['hallucination_rate']!s:<7} {r['gate_only_abstention']!s}{mark}")
    out += ["", "  Top retrieval score per question (A = answerable, X = should-abstain):"]
    out += _score_strip(questions, ungated)
    out += [""]
    for q in sorted(questions, key=lambda q: _top_score(ungated[q["question"]])):
        r = ungated[q["question"]]
        kind = "abstain" if _is_should_abstain(q) else "answer "
        model = "model refused" if r.get("abstain_reason") == "model" else "model answered"
        out.append(f"    {_top_score(r):.3f}  {kind}  {q.get('id', '?'):<32} {model}")
    return out + [""]


def cmd_sweep() -> None:
    """Step 7: sweep RETRIEVAL_THRESHOLD over the eval set and the probe set."""
    _require_clients()
    sets = [("Eval set (data/predefined + learner questions)", load_questions())]
    probe = DATA_DIR / "threshold_probe.jsonl"
    if probe.exists():
        sets.append(("Probe set (data/threshold_probe.jsonl — extra phrasings + near-miss questions, not graded)",
                     [json.loads(l) for l in probe.read_text().splitlines() if l.strip()]))
    report = [f"MP3 threshold sweep · top-k {TOP_K} · chunk {TARGET_CHUNK_SIZE} chars · "
              f"one ungated generation per question, re-gated at each threshold",
              "  hit = expected story retrieved (recorded before the gate, so it cannot move with the threshold)",
              "  grounded = answered + cites the expected story + no fabricated [n]",
              "  false-abst = answerable questions refused · gate-only-abst = should-abstain questions the",
              "  score gate alone refuses (without the prompt's backup refusal)", ""]
    dump = {}
    for title, qs in sets:
        ungated = {q["question"]: answer(q["question"], threshold=-1.0) for q in qs}
        rows = sweep_thresholds(qs, ungated, SWEEP_THRESHOLDS)
        report += _format_sweep(title, qs, ungated, rows)
        dump[title] = {"rows": rows, "answers": list(ungated.values())}
    text = "\n".join(report)
    print(text)
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / "threshold_sweep.json").write_text(json.dumps(dump, indent=2, ensure_ascii=False))


def cmd_selftest() -> None:
    """Offline checks of the MP3 logic — no OpenAI, no Qdrant, no keys."""
    ok = True

    def check(name, cond):
        nonlocal ok
        print(f"  {'✓' if cond else '✗'} {name}")
        ok = ok and cond

    docs = load_corpus(CORPUS_DIR)
    check(f"load_corpus reads the corpus ({len(docs)} docs)", len(docs) >= 1)
    if docs:
        cs = chunk_document(docs[0])
        check(f"chunk_document splits doc 0 into chunks ({len(cs)})",
              len(cs) >= 1 and all({"source", "title", "section", "text"} <= c.keys() for c in cs))

    fake = [{"source": "a.txt", "title": "A", "section": "S1", "text": "alpha", "score": 0.9},
            {"source": "b.txt", "title": "B", "section": "S2", "text": "beta", "score": 0.5}]
    ctx, srcs = format_context(fake)
    check("format_context numbers chunks [1]/[2]", "[1]" in ctx and "[2]" in ctx and len(srcs) == 2)

    v_ok = validate_citations("The adder [1] came via the ventilator [2].", 2)
    v_bad = validate_citations("An outside fact [3].", 2)
    check("validate_citations accepts real markers", v_ok["used"] == [1, 2] and not v_ok["invalid"])
    check("validate_citations flags a fabricated marker", v_bad["invalid"] == [3])

    check("should_abstain: low score → abstain", should_abstain([{"score": 0.1}], 0.3) is True)
    check("should_abstain: good score → answer", should_abstain([{"score": 0.8}], 0.3) is False)
    check("should_abstain: no chunks → abstain", should_abstain([], 0.3) is True)

    # evaluate() with a deterministic mock answer_fn (no network)
    qs = [
        {"id": "ans_hit", "question": "q1", "expected_source": "01.txt"},
        {"id": "ans_miss", "question": "q2", "expected_source": "02.txt"},
        {"id": "abstain_ok", "question": "q3", "should_abstain": True},
    ]
    def mock(q):
        if q == "q1":  # correct source retrieved + cited
            return {"answer": "A [1]", "abstained": False, "retrieved_sources": [{"source": "01.txt", "score": 0.9}],
                    "citations": [{"source": "01.txt"}], "citation_check": {"used": [1], "invalid": [], "has_citation": True}}
        if q == "q2":  # wrong source retrieved → miss + not grounded
            return {"answer": "B [1]", "abstained": False, "retrieved_sources": [{"source": "99.txt", "score": 0.9}],
                    "citations": [{"source": "99.txt"}], "citation_check": {"used": [1], "invalid": [], "has_citation": True}}
        return {"answer": ABSTAIN_MESSAGE, "abstained": True, "retrieved_sources": [{"source": "x", "score": 0.1}],
                "citations": [], "citation_check": {"used": [], "invalid": [], "has_citation": False}}
    res = evaluate(qs, mock)
    s = res["summary"]
    check("evaluate: hit rate 1/2 answerable", s["retrieval_hit_rate"] == 0.5)
    check("evaluate: grounded rate 1/2 answerable", s["grounded_rate"] == 0.5)
    check("evaluate: abstention accuracy 1/1", s["abstention_accuracy"] == 1.0)
    check("evaluate: hallucination rate 0/1", s["hallucination_rate"] == 0.0)
    check("format_eval_table renders a table", "Retrieval hit rate" in format_eval_table(res))

    print("\n✓ selftest passed" if ok else "\n✗ selftest FAILED")
    sys.exit(0 if ok else 1)


def main() -> None:
    cmds = {"ingest": cmd_ingest, "ask": cmd_ask, "eval": cmd_eval, "sweep": cmd_sweep,
            "selftest": cmd_selftest}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds:
        print(__doc__); sys.exit(0 if len(sys.argv) < 2 else 1)
    cmds[sys.argv[1]]()


if __name__ == "__main__":
    main()
