"""tests/conftest.py — make the project root importable for tests.

Adds the repo root (the directory containing this `tests/` folder's parent)
to `sys.path` so tests can do `from src.pipeline.pipeline import ...` and
`from api.main import app` from anywhere.

Capstone addition: the W3 tests mock the fake-LLM path, so force fake mode
before any test imports the pipeline. Unit tests never call the real API.
"""
import os
import sys
from pathlib import Path

os.environ["PIPELINE_USE_FAKE"] = "1"
# W6: never load the real index from .env in tests (load_dotenv does not override a set variable).
os.environ["PIPELINE_RAG_INDEX"] = ""
# W10: no semantic cache unless a test turns it on (with a temp database): answers must not leak between tests.
os.environ["PIPELINE_CACHE"] = "off"
os.environ["PIPELINE_CACHE_DB"] = ""

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


import pytest


@pytest.fixture(autouse=True)
def _isolated_answers_db(tmp_path, monkeypatch):
    """Point the API's W4 answers store at a temp file, so tests never write to data/answers.db."""
    import api.main
    monkeypatch.setattr(api.main._settings, "answers_db", tmp_path / "answers.db")
    yield tmp_path / "answers.db"
