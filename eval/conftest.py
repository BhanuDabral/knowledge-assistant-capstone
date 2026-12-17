"""eval/conftest.py — fixtures for the W11 eval suite.

Everything here is OFFLINE: synthetic rows from the real golden set and token-overlap proxies, so the
suite runs on every commit with no API key and no cost. The live numbers come from
scripts/run_ragas_eval.py and are checked from data/answers.db (test_eval_thresholds.py), never
recomputed here. EVAL_RUN=<label> python -m pytest eval  turns the threshold gate on for a new run.
"""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ["EVAL_OFFLINE"] = "1"


@pytest.fixture(scope="session")
def golden():
    from src.eval.golden import load_golden
    return load_golden(ROOT / "data" / "golden_set.jsonl")


@pytest.fixture(scope="session")
def rows(golden):
    from src.eval.harness import build_rows
    return build_rows(offline=True, golden=golden)


@pytest.fixture(scope="session")
def metrics(rows):
    from src.eval.ragas_metrics import score_offline
    return score_offline(rows)
