"""W22 — load testing: the Locust file's success check, the runner's parsing and rules, the stand-ins, and the
event-loop fix the load test led to. No Locust needed: its three names are stubbed."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
import time
import types
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from scripts import load_stub, load_test
from src.pipeline.settings import Settings
from src.rag.naive_rag import retrieve

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def locustfile(monkeypatch):
    fake = types.ModuleType("locust")
    fake.HttpUser, fake.between, fake.task = object, lambda a, b: (a, b), lambda f: f
    monkeypatch.setitem(sys.modules, "locust", fake)
    spec = importlib.util.spec_from_file_location("capstone_locustfile", ROOT / "locustfile.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("status, body, want", [
    (200, "Four principles.\n\n---\nRetrieved passages:\n- [a]", None),
    (200, "Four.\n\n---\nServed from the semantic cache (similarity 1.000…", None),
    (200, "Four princ", "stream cut short (no passages footer)"),          # the course's check would pass this
    (200, "\n\n---\nRetrieved passages:\n- [a]", "empty answer"),
    (500, "Internal Server Error", "HTTP 500")])
def test_what_counts_as_a_failed_request(locustfile, status, body, want):
    assert locustfile.problem_with(status, body) == want


def test_the_five_sample_questions_are_distinct(locustfile):
    assert len(set(locustfile.QUESTIONS)) == 5


# ─── the runner ─────────────────────────────────────────────────────────────
STATS = ("Type,Name,Request Count,Failure Count,Requests/s,50%,95%,99%,100%\n"
         "POST,/ask,200,3,7.456,4200,9100,12000,12345\nTTFT,first token,197,0,7.3,1800,2900,3000,3100\n"
         ",Aggregated,397,3,14.7,2000,9000,12000,12345\n")


def test_stats_come_from_the_ask_row_not_the_aggregate(tmp_path):
    (tmp_path / "r_stats.csv").write_text(STATS)
    s = load_test.parse_stats(tmp_path / "r_stats.csv")
    assert (s["requests"], s["error_pct"], s["rps"], s["p95_s"], s["ttft_p50_s"]) == (200, 1.5, 7.46, 9.1, 1.8)


def test_no_finished_request_is_an_error_not_a_zero(tmp_path):
    (tmp_path / "r_stats.csv").write_text("Type,Name,Request Count\n,Aggregated,0\n")
    with pytest.raises(ValueError):
        load_test.parse_stats(tmp_path / "r_stats.csv")


def test_cost_is_read_from_the_api_log():
    log = "INFO stream done  model=m  in=5 (cached 0) out=6  cost_usd=0.000178\nx\nstream done  model=m  cost_usd=0.000100"
    assert load_test.cost_in(log) == (0.000278, 2)


def test_the_knee_follows_rule_l2():
    def step(u, err, p95):
        return {"users": u, "error_pct": err, "p95_s": p95}
    assert load_test.knee([step(5, 0, 4), step(20, 0, 7.9), step(50, 0, 8.1)]) == 50
    assert load_test.knee([step(5, 0, 4), step(20, 1.2, 4)]) == 20
    assert load_test.knee([step(5, 0, 4), step(20, 1.0, 8)]) is None


def test_the_spend_guard_stops_before_the_run(monkeypatch, capsys):
    monkeypatch.setattr(load_test, "find_locust", lambda: "locust")
    monkeypatch.setattr(load_test, "run_step", lambda *a: pytest.fail("must not start"))
    assert load_test.main(["--mode", "live", "--users", "200", "--seconds", "60", "--max-usd", "0.05"]) == 1
    assert "would pass --max-usd" in capsys.readouterr().out
    assert load_test.estimate_usd(200, 60, "stub", "off") == 0


def test_stub_mode_never_sends_the_real_key(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "real")
    monkeypatch.setenv("QDRANT_API_KEY", "real")
    env = load_test.api_env("stub", "off", tmp_path)
    assert env["OPENAI_API_KEY"] == "stub" and env["QDRANT_API_KEY"] == "" and "127.0.0.1" in env["QDRANT_URL"]
    assert load_test.api_env("live", "on", tmp_path)["PIPELINE_CACHE_DB"].startswith(str(tmp_path))   # never your cache


def test_the_stand_ins_answer_in_the_real_shapes(monkeypatch):
    for name in ("EMBED_S", "SEARCH_S", "FIRST_TOKEN_S", "STREAM_S"):
        monkeypatch.setattr(load_stub, name, (0, 0))
    c = TestClient(load_stub.app)
    assert len(c.post("/v1/embeddings", json={"model": "m", "input": ["a"]}).json()["data"][0]["embedding"]) == 1536
    events = [x[6:] for x in c.post("/v1/chat/completions", json={"model": "m"}).text.split("\n\n") if x]
    assert events[-1] == "[DONE]" and json.loads(events[-2])["usage"]["completion_tokens"] == 160 == len(events) - 3
    assert len(c.post("/collections/x/points/query").json()["result"]["points"]) == 3


# ─── the bottleneck the load test found ─────────────────────────────────────
class SlowIndex:
    """A vector store whose search blocks its thread, like QdrantClient's network call."""
    meta = {"embedder": "fake"}

    def search(self, vec, k):
        time.sleep(0.15)
        return [{"chunk_id": f"g:p1:c{i}"} for i in range(k)]


def test_one_users_search_does_not_freeze_the_others():
    s = Settings(use_fake=True, retrieval_mode="dense")

    async def go():
        t0 = time.perf_counter()
        out = await asyncio.gather(*(retrieve("q", SlowIndex(), s, 3, query_vec=np.ones(4)) for _ in range(5)))
        return out, time.perf_counter() - t0
    out, took = asyncio.run(go())
    assert all([h["chunk_id"] for h in hits] == ["g:p1:c0", "g:p1:c1", "g:p1:c2"] for hits, _ in out)
    assert took < 0.45                                  # one after another would be 0.75 s
