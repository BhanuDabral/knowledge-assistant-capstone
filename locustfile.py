"""locustfile.py — W22 (M4): real load on the capstone's POST /ask.

    locust -f locustfile.py --headless --users 5 --spawn-rate 1 --run-time 60s --host http://localhost:8000

Locust lives in its own venv (requirements-load.txt), never in the app's. `python -m scripts.load_test` starts the
API, runs this file at one or more user counts and saves the numbers; use the line above for a quick manual run, or
drop --headless for Locust's web UI on http://localhost:8089.

Two changes from the course's file, both needed for honest numbers on a STREAMING endpoint:
  • /ask sends "200 OK" before the model has answered. If OpenAI refuses or drops the answer part-way, the status is
    still 200, so the course version would count a broken answer as a success. Here a request succeeds only if the
    stream ends with the passages footer that /ask always writes last.
  • The time recorded is to the LAST byte (what a user waits for). Time to the first token is a second row ("TTFT").
"""
import random
import time

from locust import HttpUser, between, task

# 5 questions the corpus answers (golden-set topics), varied so no single prompt is measured
QUESTIONS = [
    "What are the four FEAT principles set out by MAS?",
    "What four conditions must be met to rely on the PDPA's Research Exception?",
    "What are the nine dimensions of the Model AI Governance Framework for Generative AI?",
    "What are the five stages of the AI lifecycle in the MindForge framework?",
    "What is the difference between proactive and reactive transparency in Veritas Document 3C?",
]
FOOTERS = ("Retrieved passages:", "Served from the semantic cache")
TIMEOUT_S = 60


def problem_with(status: int, body: str) -> str | None:
    """Why this response is a failure, or None. A 200 with no footer is an answer that was cut short."""
    if status != 200:
        return f"HTTP {status}"
    head, found = body, False
    for f in FOOTERS:
        if f in body:
            head, found = body.split("\n\n---")[0], True
            break
    if not found:
        return "stream cut short (no passages footer)"
    return None if head.strip() else "empty answer"


class AnalystUser(HttpUser):
    """A compliance analyst: asks, reads for 1-3 s, asks again."""
    wait_time = between(1, 3)

    @task
    def ask(self):
        t0, first, parts = time.perf_counter(), None, []
        with self.client.post("/ask", json={"question": random.choice(QUESTIONS)}, stream=True,
                              catch_response=True, timeout=TIMEOUT_S, name="/ask") as r:
            try:
                for chunk in r.iter_content(chunk_size=None):
                    if chunk and first is None:
                        first = (time.perf_counter() - t0) * 1000
                    parts.append(chunk)
                why = problem_with(r.status_code, b"".join(parts).decode("utf-8", "replace"))
            except Exception as e:  # noqa: BLE001 - the server dropped the stream: that IS the measurement
                why = f"stream error: {type(e).__name__}"
            r.request_meta["response_time"] = (time.perf_counter() - t0) * 1000     # to the last byte
            if why:
                r.failure(why)
            else:
                r.success()
        if first is not None and not why:
            self.environment.events.request.fire(request_type="TTFT", name="first token", response_time=first,
                                                 response_length=0, exception=None, context={})
