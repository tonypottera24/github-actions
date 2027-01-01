import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from lib import python_coverage


class PythonCoverageTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parents[1]
        scratch = tempfile.TemporaryDirectory(dir=self.root / ".venv")
        self.addCleanup(scratch.cleanup)
        self.temp = Path(scratch.name)
        self.project = self.temp / "project with spaces"
        self.project.mkdir()
        self.output = self.temp / "output"
        self.summary = self.temp / "summary"
        (self.project / ".coveragerc").write_text(
            "[run]\nsource = sample\n[report]\nfail_under = 100\nprecision = 2\n"
        )
        (self.project / "sample.py").write_text(
            "def choose(x):\n    if x:\n        return 1\n    return 2\n"
        )
        (self.project / "test_choices.py").write_text(
            """import unittest
from sample import choose

class Tests(unittest.TestCase):
    def test_true(self):
        self.assertEqual(choose(True), 1)

    def test_false(self):
        self.assertEqual(choose(False), 2)
"""
        )

    def invoke(self, operation, *args, cli=False):
        argv = [
            operation,
            "--directory",
            str(self.project.relative_to(self.root)),
            "--python",
            str(Path(sys.executable).relative_to(self.root)),
            *args,
        ]
        with patch.dict(
            os.environ,
            GITHUB_WORKSPACE=str(self.root),
            RUNNER_TEMP=str(self.temp),
            GITHUB_OUTPUT=str(self.output),
            GITHUB_STEP_SUMMARY=str(self.summary),
        ):
            if cli:
                return subprocess.run(
                    [sys.executable, "-I", python_coverage.__file__, *argv],
                    capture_output=True,
                ).returncode
            with redirect_stdout(io.StringIO()):
                return python_coverage.main(argv)

    def measure(self, name, *args):
        result = self.invoke(
            "run", "--module=unittest", "--arguments", json.dumps([name]), *args
        )
        self.assertEqual(result, 0)
        return Path(self.output.read_text().splitlines()[-1].removeprefix("data-file="))

    def test_gate_summarizes_only_the_selected_data_and_suites_can_append(self):
        first = self.measure("test_choices.Tests.test_true")
        second = self.measure("test_choices.Tests.test_false")
        self.assertNotEqual(first, second)
        neighbor = first.with_suffix(".coverage.other")
        neighbor.write_bytes(second.read_bytes())
        original = first.read_bytes()
        result = self.invoke("report", "--data-file", str(first))
        self.assertEqual(result, 2)
        self.assertIn("sample", self.summary.read_text())
        self.assertIn("Branch", self.summary.read_text())
        self.assertEqual(original, first.read_bytes())
        self.assertEqual(neighbor.read_bytes(), second.read_bytes())
        combined = self.measure(
            "test_choices.Tests.test_false", "--append-to", str(first)
        )
        self.assertEqual(first, combined)
        result = self.invoke("report", "--data-file", str(combined))
        self.assertEqual(result, 0)
        self.assertIn("100.00", self.summary.read_text())

    def test_invalid_suite_and_missing_data_fail(self):
        for args in ('"discover"', '["test_choices.Tests.test_missing"]'):
            with self.subTest(args=args):
                result = self.invoke(
                    "run", "--module=unittest", "--arguments", args, cli=True
                )
                self.assertNotEqual(result, 0)
                self.assertFalse(self.output.exists())
        result = self.invoke("report", "--data-file=absent", cli=True)
        self.assertNotEqual(result, 0)
        self.assertFalse(self.summary.exists())

    def test_append_requires_an_earlier_measurement(self):
        foreign = self.project / ".coverage"
        foreign.write_bytes(b"keep")
        with self.assertRaises(ValueError):
            self.invoke(
                "run",
                "--module=unittest",
                "--arguments=[]",
                "--append-to",
                str(foreign),
            )
        self.assertEqual(foreign.read_bytes(), b"keep")
