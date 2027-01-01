import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lib.node_coverage import evaluate, inventory, report


class NodeCoverageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        (self.root / "src").mkdir()
        (self.root / "src/a.mjs").write_text("[1].map(x => x);\n")
        self.path = self.root / "coverage/measurement.json"
        self.path.parent.mkdir()
        self.policy = {
            "version": 1,
            "source_roots": ["src"],
            "excluded": {},
            "minimum_tests": 2,
            "gates": [
                {
                    "name": "callbacks",
                    "patterns": ["src/*.mjs"],
                    "min_lines": 100,
                    "min_functions": 100,
                },
            ],
        }
        (self.root / "policy.json").write_text(json.dumps(self.policy))
        self.data = {
            "version": 1,
            "tool": "node:test",
            "runtime": "v26.15.1",
            "policy": "policy.json",
            "tests": 1,
            "seconds": 1,
            "revision": "a" * 40,
            "files": [
                {
                    "path": "src/a.mjs",
                    "totalLineCount": 1,
                    "coveredLineCount": 1,
                    "lines": [{"line": 1, "count": 1}],
                    "totalFunctionCount": 1,
                    "coveredFunctionCount": 0,
                    "functions": [{"line": 1, "name": "", "count": 0}],
                }
            ],
        }

    def publish(self):
        self.path.write_text(json.dumps(self.data))
        with patch("lib.node_coverage.revision", return_value="a" * 40):
            return report(self.root, "coverage/measurement.json", "")

    def test_missing_tests_and_unexecuted_callback_fail_after_rendering(self):
        self.assertEqual(self.publish(), 1)
        markdown = self.path.with_name("summary.md").read_text()
        self.assertIn("Expected at least 2 passing tests", markdown)
        self.assertIn("callbacks functions: 0.00% is below 100%", markdown)
        self.assertIn("100.00% | 100.00% | 0.00%", markdown)

    def test_rejects_wrong_revision_missing_files_and_inconsistent_counts(self):
        self.data["revision"] = "b" * 40
        with self.assertRaisesRegex(ValueError, "revision"):
            self.publish()
        self.data["revision"] = "a" * 40
        (self.root / "src/unloaded.js").touch()
        with self.assertRaisesRegex(ValueError, "every declared source"):
            self.publish()
        self.policy["excluded"] = {"src/unloaded.js": "local development server"}
        (self.root / "policy.json").write_text(json.dumps(self.policy))
        self.data["files"][0]["coveredFunctionCount"] = 1
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            self.publish()

    def test_rejects_stale_exclusions_and_paths_outside_project(self):
        self.policy["excluded"] = {"src/missing.js": "obsolete"}
        with self.assertRaisesRegex(ValueError, "exclusion"):
            inventory(self.root, self.policy)
        self.policy["source_roots"] = ["../other"]
        with self.assertRaisesRegex(ValueError, "path"):
            inventory(self.root, self.policy)

    def test_compares_exact_counts_and_rejects_empty_groups(self):
        rows = [
            {
                "path": "src/a.mjs",
                "lines": {"count": 50000, "covered": 49999},
                "functions": {"count": 1, "covered": 1},
            }
        ]
        _, errors = evaluate(self.policy, rows, 2)
        self.assertEqual(len(errors), 1)
        self.policy["gates"][0]["patterns"] = ["src/other*"]
        with self.assertRaisesRegex(ValueError, "no measured"):
            evaluate(self.policy, rows, 2)
