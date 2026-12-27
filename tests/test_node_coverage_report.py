import unittest

from lib.node_coverage_report import render_summary


class NodeCoverageReportTests(unittest.TestCase):
    def test_render_summary_displays_measured_coverage_and_failed_gates(self):
        report = {
            "tool": "c8 12.0.0",
            "runtime": "v26.0.0",
            "tests": 4,
            "revision": "a" * 40,
            "seconds": 1.23,
            "gates": [{
                "name": "overall",
                "lines": {"percent": 83.3333, "minimum": 85},
                "functions": {"percent": 100, "minimum": 90},
            }],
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
