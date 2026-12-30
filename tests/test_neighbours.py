"""tests/test_neighbours.py — neighbouring chunks (src/rag/neighbours.py), the labels and the holdout set. Offline."""
import asyncio
import importlib.util
import json
import re
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from src.eval.golden import load_golden
from src.pipeline.settings import Settings
from src.rag import naive_rag as rag
from src.rag.neighbours import add_neighbours, join_text
from src.rag.prompt import format_context

ROOT = Path(__file__).resolve().parent.parent


def _chunk(doc, i, text=None):
    return {"chunk_id": f"{doc}:p{i // 3 + 1}:c{i}", "source": f"{doc}.pdf", "page_start": i // 3 + 1,
            "page_end": i // 3 + 1, "text": text or f"{doc} part {i}."}


class Index:
    """Two documents of 6 chunks, listed out of order as Qdrant's scroll may return them."""
    def __init__(self):
        self.chunks = [_chunk(d, i) for d in ("a", "b") for i in (3, 0, 5, 1, 4, 2)]
        self.calls = 0

    def source_chunks(self, source):
        self.calls += 1
        return [c for c in self.chunks if c["source"] == source]


def _hit(doc, i):
    return {**_chunk(doc, i), "score": 0.5}


def test_one_before_two_after_in_reading_order():
    h, = add_neighbours([_hit("a", 2)], Index(), 1, 2)
    assert h["text"] == "a part 1. a part 2. a part 3. a part 4."
    assert h["neighbours"] == ["a:p1:c1", "a:p2:c3", "a:p2:c4"]
    assert (h["chunk_id"], h["score"], h["page_start"], h["page_end"]) == ("a:p1:c2", 0.5, 1, 2)


def test_stops_at_the_ends_of_a_document():
    first, = add_neighbours([_hit("a", 0)], Index(), 1, 2)
    last, = add_neighbours([_hit("a", 5)], Index(), 1, 2)
    assert first["neighbours"] == ["a:p1:c1", "a:p1:c2"] and last["neighbours"] == ["a:p2:c4"]
    assert "b part" not in last["text"]


def test_nothing_is_sent_twice_and_hits_are_never_absorbed():
    hits = [_hit("a", 2), _hit("a", 3), _hit("a", 1), _hit("b", 0)]
    out = add_neighbours(hits, Index(), 1, 2)
    assert [h["chunk_id"] for h in out] == [h["chunk_id"] for h in hits]          # same hits, same order
    sent = [h["chunk_id"] for h in out] + [n for h in out for n in h["neighbours"]]
    assert len(sent) == len(set(sent))
    assert {"a:p1:c0", "a:p2:c4", "a:p2:c5"} <= set(sent)                         # the block of three grew at both ends


def test_join_drops_the_chunkers_overlap():
    assert join_text("used to make any decision that affects", "any decision that affects the individual") == \
        "used to make any decision that affects the individual"
    assert join_text("One sentence.", "Another one.") == "One sentence. Another one."
    assert join_text("the end", "end of it") == "the end end of it"               # 3 repeated letters are not an overlap


def test_the_input_hits_are_not_changed():
    hit = _hit("a", 2)
    add_neighbours([hit], Index(), 1, 2)
    assert hit["text"] == "a part 2." and "neighbours" not in hit


def test_document_list_is_cached():
    index = Index()
    for _ in range(3):
        add_neighbours([_hit("a", 2), _hit("a", 5)], index, 1, 1)
    assert index.calls == 1


def test_an_updated_document_is_read_again():
    """W10 updates keep the chunk ids: old neighbours must not be joined to the new text."""
    index = Index()
    add_neighbours([_hit("a", 2)], index, 1, 1)                                   # the old version is now kept in memory
    index.chunks = [_chunk("a", i, f"new {i}.") for i in range(6)]
    h, = add_neighbours([{**_chunk("a", 2, "new 2."), "score": 0.5}], index, 1, 1)
    assert h["text"] == "new 1. new 2. new 3." and index.calls == 2


def test_lookup_failure_returns_the_plain_hits(caplog):
    class Down(Index):
        def source_chunks(self, source):
            raise ConnectionError("qdrant is down")
    hits = [_hit("a", 2)]
    assert add_neighbours(hits, Down(), 1, 2) == hits
    assert "neighbour lookup failed" in caplog.text


def test_unknown_chunk_keeps_the_hit():
    gone = {**_hit("a", 2), "chunk_id": "a:p9:c99"}
    assert add_neighbours([gone], Index(), 1, 2) == [gone]


# ─── the switch ──────────────────────────────────────────────────────────────

def test_default_is_one_before_two_after_and_zero_turns_it_off(monkeypatch):
    monkeypatch.delenv("PIPELINE_RAG_NEIGHBOURS", raising=False)
    assert Settings(use_fake=True).rag_neighbours == (1, 2)
    monkeypatch.setenv("PIPELINE_RAG_NEIGHBOURS", "0,0")
    assert Settings(use_fake=True).rag_neighbours == (0, 0)


@pytest.mark.parametrize("bad", ["2", "one,two", "1,9", "-1,2", "1,2,3"])
def test_a_wrong_value_stops_at_start_up(monkeypatch, bad):
    monkeypatch.setenv("PIPELINE_RAG_NEIGHBOURS", bad)
    with pytest.raises((ValueError, ValidationError)):
        Settings(use_fake=True)


@pytest.fixture
def small_index(tmp_path):
    (tmp_path / "c").mkdir()
    (tmp_path / "c" / "feat.txt").write_text(" ".join(f"Rule {i} covers fairness topic {i}." for i in range(40)))
    return asyncio.run(rag.build_index(tmp_path / "c", Settings(use_fake=True), size=120, chunker="sentence"))


def test_retrieve_off_is_unchanged_and_on_widens_the_same_hits(small_index):
    q = "Rule 12 fairness topic"
    off, _ = asyncio.run(rag.retrieve(q, small_index, Settings(use_fake=True, rag_neighbours=(0, 0)), k=2))
    plain = small_index.search(asyncio.run(rag.embed_question(q, small_index, Settings(use_fake=True)))[0], 2)
    assert off == plain and "neighbours" not in off[0]
    on, _ = asyncio.run(rag.retrieve(q, small_index, Settings(use_fake=True, rag_neighbours=(1, 2)), k=2))
    assert [h["chunk_id"] for h in on] == [h["chunk_id"] for h in off]
    assert all(len(a["text"]) > len(b["text"]) for a, b in zip(on, off))
    assert format_context(on).count("[feat") == 2                                 # still one citable id per passage


# ─── labels, holdout and the evaluation tools ───────────────────────────────

def _script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_labels_cover_the_18_answerable_questions():
    labels = json.loads((ROOT / "data/passage_labels.json").read_text())["labels"]
    golden = load_golden(ROOT / "data/golden_set.jsonl")
    assert sorted(labels) == [e.id for e in golden if e.bucket != "edge"]
    ids = [c for v in labels.values() for s in v["any_of"] for c in s]
    assert ids and all(re.fullmatch(r"[a-z0-9][a-z0-9._-]*:p\d+:c\d+", c) for c in ids)


def test_holdout_is_20_new_questions():
    hold = load_golden(ROOT / "data/holdout_set.jsonl")
    assert [e.id for e in hold] == [f"u{i:03d}" for i in range(1, 21)]
    assert sum(e.bucket == "edge" for e in hold) == 2
    golden = {e.question.lower() for e in load_golden(ROOT / "data/golden_set.jsonl")}
    assert not golden & {e.question.lower() for e in hold}


def test_coverage_and_cause():
    m = _script("label_coverage")
    sets = [["x", "y"], ["z"]]
    assert m.covered(sets, {"x", "y"}) == m.covered(sets, {"z"}) == "all"
    assert m.covered(sets, {"x"}) == "part" and m.covered(sets, {"q"}) == "none"
    assert m.cause(sets, {"z"}, 0, 2) == "retrieved, but answered wrongly"
    assert m.cause(sets, set(), 2, 2) == "works" and m.cause(sets, set(), 1, 2) == "not retrieved"


def test_rows_accepts_another_question_set():
    m = _script("run_ragas_eval")
    a = m.parse_args(["rows", "--label", "x", "--questions", "data/holdout_set.jsonl"])
    assert a.questions == Path("data/holdout_set.jsonl")
    assert m.parse_args(["rows", "--label", "x"]).questions is None


def test_compare_runs_reports_accuracy_and_broken_questions():
    m = _script("compare_runs")
    row = dict(faithfulness=None, context_recall=None, context_precision=None, latency_ms=1000, cost_usd=0.0, cache_hit=0)
    runs = {l: {g: {"golden_id": g, "task_success": s, "accuracy": acc, **row} for g, s, acc in rows}
            for l, rows in {"a1": [("g001", 1, 4), ("g002", 0, 2)], "a2": [("g001", 1, 4), ("g002", 0, 2)],
                            "b1": [("g001", 0, 2), ("g002", 1, 4)], "b2": [("g001", 0, 2), ("g002", 1, 3)]}.items()}
    out = m.render(runs, ["a1", "a2"], ["b1", "b2"], "A", "B", frozenset())
    assert "A 3.00 → B 2.75 (-0.25)" in out
    assert "Got worse in every run (all A runs succeed, all B runs fail): 1 (g001)" in out


def test_ask_endpoint_uses_the_widened_passages(small_index, monkeypatch):
    """POST /ask end to end, offline: the model's context has the neighbours; the footer lists the same 2 passages."""
    from fastapi.testclient import TestClient

    import api.main as m
    seen = {}

    async def fake_stream(question, settings, context=None, **_):
        seen["context"] = context
        yield "An answer."
    monkeypatch.setattr(m, "_index", small_index)
    monkeypatch.setattr(m, "_settings", Settings(use_fake=True, cache_enabled=False, rag_k=2, rag_neighbours=(1, 2)))
    monkeypatch.setattr(m, "stream_answer", fake_stream)
    client = TestClient(m.app)
    body = client.post("/ask", json={"question": "Rule 12 fairness topic"}).text
    assert body.startswith("An answer.") and body.count("- [feat") == 2
    plain = small_index.search(asyncio.run(rag.embed_question("Rule 12 fairness topic", small_index,
                                                              Settings(use_fake=True)))[0], 2)
    assert len(seen["context"]) > 1.5 * len(format_context(plain))
    assert client.get("/metrics").json()["retrieval"]["neighbours"] == [1, 2]
