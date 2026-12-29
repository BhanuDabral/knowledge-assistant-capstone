"""tests/test_clinic.py — W13 tool-design clinic: the reference tools lint clean, each broken tool fails its
principle, the grader works, and the linter fix for Optional (anyOf) parameters."""
import pytest

from scripts import tool_clinic as tc


def test_every_capstone_tool_passes_all_four_principles():
    specs = tc._good_specs()
    assert [s.name for s in specs] == ["search_documents", "query_sql", "calculate", "search_web",
                                       "send_answer_email", "get_passage_context", "escalate_to_human"]   # + W20
    for spec in specs:
        assert all(ok for _, ok, _ in tc.lint(spec)), spec.name


@pytest.mark.parametrize("case", tc.CASES, ids=[c.id for c in tc.CASES])
def test_each_broken_tool_fails_its_designated_principle(case):
    assert case.principle in {p for p, ok, _ in tc.lint(case.spec) if not ok}


def test_grade_accepts_the_right_principle_only(capsys):
    case = tc.CASES[0]
    wrong = next(p for p in tc.PRINCIPLES if p != case.principle)
    assert tc.cmd_grade(case.id, case.principle) == 0
    assert tc.cmd_grade(case.id, wrong) == 1
    assert tc.cmd_grade(case.id, "vibes") == 1


def test_optional_parameters_count_as_typed():
    """Course linter bug: Pydantic renders Optional[...] as anyOf, which the course counted as untyped."""
    typed = tc.ToolSpec("search_documents", "Use this to search the documents. Returns passages, with ids.",
                        {"query": {"type": "string"}, "publisher": {"anyOf": [{"enum": ["MAS"]}, {"type": "null"}]}},
                        ["query"], idempotent=True)
    assert dict((p, ok) for p, ok, _ in tc.lint(typed))["schema"] is True
    loose = tc.ToolSpec("fetch_records", "Use this to fetch records. Returns rows, only for orders.",
                        {"filter": {}, "limit": {"type": "any"}}, [], idempotent=True)
    assert dict((p, ok) for p, ok, _ in tc.lint(loose))["schema"] is False


def test_run_all_is_the_smoke_check(capsys):
    tc.cmd_run_all()
    assert "reference tools lint clean" in capsys.readouterr().out
