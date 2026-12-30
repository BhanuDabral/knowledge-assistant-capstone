"""tests/test_m4_layout.py — Capstone Milestone 4: the files the brief names exist and hold what it asks for. Offline."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("path", [
    "experiments/multi-agent/supervisor.py", "docs/adr/0001-capstone-framing.md", "docs/adr/0002-api-contract.md",
    "docs/adr/0003-retrieval-architecture.md", "docs/adr/0004-tool-architecture.md",
    "docs/adr/0005-multi-agent-decision.md", "docs/experiments/m4-multi-agent.md", "docs/kpi/wk22-snapshot.md"])
def test_every_file_the_brief_names_exists(path):
    assert (ROOT / path).is_file()


def test_adr_numbers_are_unique():
    """0005 was the failure-oriented design until M4; the brief gives that number to the multi-agent decision."""
    numbers = [p.name[:4] for p in (ROOT / "docs" / "adr").glob("0*.md") if p.name != "0001-stakeholder-map.md"]
    assert sorted(numbers) == [f"{n:04d}" for n in range(1, 10)]


def test_the_decision_record_has_every_section_the_brief_asks_for():
    text = (ROOT / "docs" / "adr" / "0005-multi-agent-decision.md").read_text(encoding="utf-8").lower()
    for heading in ("context", "decision", "rationale", "experiment results", "alternatives considered",
                    "trade-offs accepted", "conditions for revisiting"):
        assert f". {heading}" in text, heading


def test_the_one_pager_is_400_to_500_words():
    text = (ROOT / "docs" / "dr" / "dr4-onepager.md").read_text(encoding="utf-8")
    assert 400 <= sum(any(c.isalnum() for c in w) for w in text.split()) <= 500


def test_the_app_does_not_import_the_experiment():
    for p in [*(ROOT / "src").rglob("*.py"), *(ROOT / "api").rglob("*.py")]:
        assert "multi-agent" not in p.read_text(encoding="utf-8") and "SupervisorTeam" not in p.read_text(encoding="utf-8"), p
