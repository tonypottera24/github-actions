import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lib.coverage_report import write_summary
from lib.node_coverage_report import render_summary

FIXTURE = (
    Path(__file__).resolve().parents[1] / ".github/fixtures/report-node-coverage.json"
)


class NodeCoverageReportTests(unittest.TestCase):
    def test_write_summary_preserves_existing_job_summary_content(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            (workspace / "summary.json").write_bytes(FIXTURE.read_bytes())
            step_summary = workspace / "job-summary.md"
            step_summary.write_text("Earlier summary\n")
            with patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(step_summary)}):
                write_summary(workspace, Path("summary.json"), render_summary)

            markdown = (workspace / "summary.md").read_text()
            self.assertIn("- FAILED: overall lines: 83.33% is below 85%", markdown)
            self.assertEqual(step_summary.read_text(), "Earlier summary\n" + markdown)

    def test_write_summary_rejects_report_outside_checkout(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workspace = root / "workspace"
            workspace.mkdir()
            (root / "summary.json").write_bytes(FIXTURE.read_bytes())

            with self.assertRaisesRegex(ValueError, "inside the checkout"):
                write_summary(workspace, Path("../summary.json"), render_summary)
            self.assertFalse((root / "summary.md").exists())

    def test_render_summary_displays_measured_coverage_and_failed_gates(self):
        report = {
            "tool": "c8 12.0.0",
            "runtime": "v26.0.0",
            "tests": 4,
            "revision": "a" * 40,
            "seconds": 1.23,
            "gates": [
                {
                    "name": "overall",
                    "lines": {"percent": 83.3333, "minimum": 85},
                    "functions": {"percent": 100, "minimum": 90},
                }
            ],
            "errors": ["overall lines: 83.33% is below 85%"],
        }
        self.assertEqual(
            render_summary(report, scope_note="Includes all production source."),
            "## Node code coverage\n\n"
            "c8 12.0.0; v26.0.0; 4 executed tests; "
            f"revision `{'a' * 40}`.\n\n"
            "| Scope | Lines | Minimum | Functions | Minimum |\n"
            "| --- | ---: | ---: | ---: | ---: |\n"
            "| overall | 83.33% | 85.00% | 100.00% | 90.00% |\n\n"
            "Includes all production source.\n\n"
            "Elapsed: 1.23 seconds.\n"
            "- FAILED: overall lines: 83.33% is below 85%\n",
        )
