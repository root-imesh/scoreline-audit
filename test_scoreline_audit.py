import io
import json
import math
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from scoreline_audit import compare, csv_rows, evaluate, fpai_rows, load_dataset, render, write_dashboard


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


class ModelComparisonTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(__file__).resolve().parent
        self.dataset = load_dataset([self.folder / "example_models.json"])

    def test_metrics(self):
        result = compare(self.dataset)
        self.assertEqual(result["scope"]["common_fixtures"], 3)
        ref = result["models"]["reference"]
        self.assertEqual(ref["correct"], 1)
        self.assertEqual(ref["top_k"]["3"]["hits"], 2)
        self.assertEqual(ref["top_k"]["5"]["hits"], 3)
        self.assertIsNone(ref["top_k"]["10"]["accuracy"])
        self.assertEqual(ref["outcome"]["confusion"], [[1, 0, 0], [1, 0, 0], [0, 0, 1]])
        self.assertAlmostEqual(ref["score_log_loss"]["mean"], -math.log(0.10 * 0.18 * 0.09) / 3)

    def test_filters_and_missing_fixtures(self):
        filtered = compare(self.dataset, season="2025-26", team="North FC")
        self.assertEqual(filtered["scope"]["common_fixtures"], 2)
        self.assertEqual(filtered["models"]["reference"]["correct"], 0)
        self.dataset["fixtures"][0]["predictions"].pop("challenger")
        self.assertEqual(compare(self.dataset)["scope"]["common_fixtures"], 2)
        self.assertEqual(compare(self.dataset, ["reference"])["scope"]["common_fixtures"], 3)
        self.assertIsNone(compare(self.dataset, team="Unknown")["models"]["reference"])

    def test_legacy_input(self):
        result = compare(load_dataset([self.folder / "example.csv"]))["models"]["example"]
        self.assertEqual(result["correct"], 2)
        self.assertEqual(result["outcome"]["matches"], 0)
        self.assertIsNone(result["top_k"]["3"]["accuracy"])
        self.assertEqual(result["probability_check"]["matches"], 6)

    def test_conflicting_results_and_invalid_rankings(self):
        rows = json.loads((self.folder / "example_models.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "invalid.json"
            rows["challenger"][0]["actual_home"] = 3
            path.write_text(json.dumps(rows), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "conflicting actual"):
                load_dataset([path])
            rows["challenger"][0]["actual_home"] = 2
            rows["reference"][0]["ranked_scores"][1]["p"] = 0.2
            path.write_text(json.dumps(rows), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "descending order"):
                load_dataset([path])
            rows["reference"][0]["ranked_scores"][1]["p"] = 0.13
            rows["reference"][0]["outcomes"] = [0.5, 0.4, 0.2]
            path.write_text(json.dumps(rows), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "sum to one"):
                load_dataset([path])

    def test_report_escapes_uploaded_metadata(self):
        marker = "</script><script>alert('test')</script>"
        self.dataset["fixtures"][0]["home"] = marker
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "report.html"
            write_dashboard(path, self.dataset)
            content = path.read_text(encoding="utf-8")
            self.assertNotIn(marker, content)
            raw = content.split('<script type="application/json" id="audit-data">', 1)[1].split("</script>", 1)[0]
            self.assertEqual(json.loads(raw), self.dataset)

    @unittest.skipUnless(shutil.which("node"), "Node.js unavailable for browser-engine parity check")
    def test_browser_metrics_match_python(self):
        script = """
const core = require('./audit_metrics.js');
let raw = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', chunk => raw += chunk);
process.stdin.on('end', () => {
  const data = JSON.parse(raw);
  console.log(JSON.stringify(core.compare(data, data.models, '2025-26', 'North FC').report));
});
"""
        run = subprocess.run(["node", "-e", script], input=json.dumps(self.dataset),
                             text=True, encoding="utf-8", capture_output=True, check=True,
                             cwd=self.folder)
        expected = compare(self.dataset, season="2025-26", team="North FC")
        got = json.loads(run.stdout)

        def compare_tree(left, right):
            if isinstance(left, dict):
                self.assertEqual(left.keys(), right.keys())
                for key in left:
                    compare_tree(left[key], right[key])
            elif isinstance(left, list):
                self.assertEqual(len(left), len(right))
                for a, b in zip(left, right):
                    compare_tree(a, b)
            elif isinstance(left, float):
                self.assertAlmostEqual(left, right)
            else:
                self.assertEqual(left, right)

        compare_tree(expected, got)


if __name__ == "__main__":
    unittest.main()
