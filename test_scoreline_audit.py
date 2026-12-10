import io
import json
import unittest
from pathlib import Path

from scoreline_audit import csv_rows, evaluate, fpai_rows, render


class AuditTests(unittest.TestCase):
    def test_example(self):
        with Path(__file__).with_name("example.csv").open() as stream:
            report = evaluate(csv_rows(stream))
        self.assertEqual((report["matches"], report["correct"], report["always_1_1_correct"]), (6, 2, 2))
        row = report["distribution"][0]
        self.assertEqual((row["score"], row["picked"], row["actual"], row["correct"]), ("1-1", 4, 2, 1))
        self.assertAlmostEqual(row["gap_pp"], 100 / 3)
        self.assertAlmostEqual(report["probability_check"]["expected_hits"], 0.85)
        self.assertIn("2/6 (33.3%)", render(report))

    def test_fpai_format(self):
        data = [{"match_id": "f", "hg": 0, "ag": 2, "summary": {"top_scores": [
            {"home": 0, "away": 2, "p": 0.2}, {"home": 0, "away": 0, "p": 0.1}]}}]
        self.assertEqual(evaluate(fpai_rows(io.StringIO(json.dumps(data))))["correct"], 1)

    def test_partial_probability_coverage(self):
        report = evaluate([("a", 1, 1, 1, 1, None), ("b", 0, 1, 1, 0, 0)])
        self.assertEqual(report["probability_check"], {"matches": 1, "expected_hits": 0, "observed_hits": 0})

    def test_bad_records(self):
        for row in [("", 0, 0, 0, 0, None), ("a", -1, 0, 0, 0, None),
                    ("a", 0, 0, "", 0, None), ("a", True, 0, 0, 0, None),
                    ("a", 0, 0, 0, 0, "NaN"), ("a", 0, 0, 0, 0, 1.01)]:
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "record 1"):
                evaluate([row])

    def test_duplicate_id(self):
        with self.assertRaisesRegex(ValueError, "duplicate match_id"):
            evaluate([(" a", 1, 1, 0, 0, None), ("a ", 0, 0, 0, 0, None)])

    def test_empty_or_incomplete_inputs(self):
        with self.assertRaisesRegex(ValueError, "no completed"):
            evaluate([])
        with self.assertRaisesRegex(ValueError, "missing CSV columns"):
            evaluate(csv_rows(io.StringIO("id,score\n1,2\n")))
        with self.assertRaisesRegex(ValueError, "forecast 1"):
            evaluate(fpai_rows(io.StringIO('[{"summary":{"top_scores":[]}}]')))


if __name__ == "__main__":
    unittest.main()
