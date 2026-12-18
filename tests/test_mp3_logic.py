"""Edge-case tests for the four MP3 functions (offline, stdlib unittest only).

The course `selftest` checks the happy path; these pin down the cases it does not:
grouped markers, duplicates, unsorted chunks, boundary scores, empty question sets.

    python -m unittest discover -s tests -v
"""
import os
import sys
import unittest
from pathlib import Path

# Import the module with no credentials so the clients stay None (pure logic only).
os.environ.pop("QDRANT_URL", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mp3_grounded_qa as m  # noqa: E402


class FormatContext(unittest.TestCase):
    def test_numbering_and_parallel_sources(self):
        chunks = [{"source": "a.txt", "title": "A", "section": "S1", "text": "alpha", "score": 0.9},
                  {"source": "b.txt", "title": "B", "section": "S2", "text": "beta", "score": 0.5}]
        ctx, srcs = m.format_context(chunks)
        self.assertTrue(ctx.startswith('[1] (from "A" — S1)\nalpha'))
        self.assertIn('\n\n[2] (from "B" — S2)\nbeta', ctx)
        self.assertEqual([s["n"] for s in srcs], [1, 2])
        self.assertEqual(srcs[1], {"n": 2, "source": "b.txt", "title": "B", "section": "S2", "score": 0.5})

    def test_empty(self):
        self.assertEqual(m.format_context([]), ("", []))


class ValidateCitations(unittest.TestCase):
    def test_grouped_and_adjacent_markers(self):
        v = m.validate_citations("Clay [1, 2] dug a tunnel [3][1].", 3)
        self.assertEqual(v, {"used": [1, 2, 3], "invalid": [], "has_citation": True})

    def test_fabricated_inside_group(self):
        v = m.validate_citations("A claim [2, 7].", 3)
        self.assertEqual(v["used"], [2])
        self.assertEqual(v["invalid"], [7])

    def test_zero_is_invalid(self):
        self.assertEqual(m.validate_citations("x [0]", 3)["invalid"], [0])

    def test_no_markers(self):
        self.assertEqual(m.validate_citations("No citations here.", 3),
                         {"used": [], "invalid": [], "has_citation": False})

    def test_only_fabricated_means_no_citation(self):
        v = m.validate_citations("Outside fact [9].", 3)
        self.assertFalse(v["has_citation"])
        self.assertEqual(v["invalid"], [9])


class ShouldAbstain(unittest.TestCase):
    def test_uses_max_not_first(self):
        self.assertFalse(m.should_abstain([{"score": 0.1}, {"score": 0.5}], 0.3))

    def test_boundary_score_answers(self):
        self.assertFalse(m.should_abstain([{"score": 0.3}], 0.3))   # gate is "below", not "at or below"

    def test_missing_score_abstains(self):
        self.assertTrue(m.should_abstain([{"text": "no score"}], 0.3))


class Evaluate(unittest.TestCase):
    @staticmethod
    def _r(abstained, retrieved, cited, used, invalid=()):
        return {"abstained": abstained,
                "retrieved_sources": [{"source": s, "score": 0.6} for s in retrieved],
                "citations": [{"source": s} for s in cited],
                "citation_check": {"used": list(used), "invalid": list(invalid), "has_citation": bool(used)}}

    def test_invalid_marker_blocks_grounded(self):
        qs = [{"id": "a", "question": "q", "expected_source": "01.txt"}]
        res = m.evaluate(qs, lambda q: self._r(False, ["01.txt"], ["01.txt"], [1], invalid=[5]))
        self.assertEqual(res["summary"]["grounded_rate"], 0.0)
        self.assertEqual(res["summary"]["retrieval_hit_rate"], 1.0)

    def test_false_abstention_is_hit_but_not_grounded(self):
        qs = [{"id": "a", "question": "q", "expected_source": "01.txt"}]
        res = m.evaluate(qs, lambda q: self._r(True, ["01.txt"], [], []))
        row = res["rows"][0]
        self.assertEqual((row["hit"], row["grounded"], row["ok"]), (True, False, False))

    def test_abstain_markers_and_hallucination(self):
        qs = [{"id": "n", "question": "q1", "expected_source": None},
              {"id": "s", "question": "q2", "expected_source": "ABSTAIN"},
              {"id": "f", "question": "q3", "should_abstain": True}]
        answers = {"q1": self._r(True, [], [], []), "q2": self._r(True, [], [], []),
                   "q3": self._r(False, ["02.txt"], ["02.txt"], [1])}
        s = m.evaluate(qs, lambda q: answers[q])["summary"]
        self.assertEqual((s["n_abstain"], s["abstention_accuracy"], s["hallucination_rate"]), (3, 0.67, 0.33))
        self.assertIsNone(s["retrieval_hit_rate"])      # no answerable questions → None, not 0.0

    def test_table_renders_dash_cells(self):
        qs = [{"id": "f", "question": "q", "should_abstain": True}]
        table = m.format_eval_table(m.evaluate(qs, lambda q: self._r(True, [], [], [])))
        self.assertIn("abstain  -", table)


class Sweep(unittest.TestCase):
    def test_gate_and_sweep(self):
        def r(score, abstained=False, src="01.txt"):
            return {"abstained": abstained, "abstain_reason": "model" if abstained else None,
                    "retrieved_sources": [{"source": src, "score": score}],
                    "citations": [] if abstained else [{"source": src}],
                    "citation_check": {"used": [] if abstained else [1], "invalid": [],
                                       "has_citation": not abstained}}
        qs = [{"id": "a", "question": "qa", "expected_source": "01.txt"},
              {"id": "x", "question": "qx", "should_abstain": True},     # in-domain: model refuses
              {"id": "o", "question": "qo", "should_abstain": True}]     # out-of-domain: model answers
        ungated = {"qa": r(0.55), "qx": r(0.50, abstained=True), "qo": r(0.15)}
        self.assertIs(m.gate_result(ungated["qa"], 0.5), ungated["qa"])
        self.assertEqual(m.gate_result(ungated["qa"], 0.6)["abstain_reason"], "score_gate")
        rows = {row["threshold"]: row for row in m.sweep_thresholds(qs, ungated, [0.1, 0.3, 0.6])}
        self.assertEqual((rows[0.1]["hallucination_rate"], rows[0.1]["grounded_rate"]), (0.5, 1.0))
        self.assertEqual((rows[0.3]["abstention_accuracy"], rows[0.3]["gate_only_abstention"]), (1.0, 0.5))
        self.assertEqual((rows[0.6]["false_abstention_rate"], rows[0.6]["retrieval_hit_rate"]), (1.0, 1.0))


if __name__ == "__main__":
    unittest.main()
