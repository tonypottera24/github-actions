import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class GoActions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        runner = Path(tmp.name)
        self.checkout = runner / "checkout"
        self.module = self.checkout / "sample module"
        shutil.copytree(ROOT / ".github/fixtures/go", self.module)
        self.output = runner / "output"
        self.summary = runner / "summary"
        self.env = dict(
            os.environ,
            GITHUB_WORKSPACE=str(self.checkout),
            RUNNER_TEMP=str(runner),
            GITHUB_OUTPUT=str(self.output),
            GITHUB_STEP_SUMMARY=str(self.summary),
        )

    def invoke(self, *args):
        return subprocess.run(
            [sys.executable, "-I", *args, f"--directory={self.module.name}"],
            cwd=self.checkout,
            env=self.env,
            capture_output=True,
            text=True,
        )

    def quality(self):
        return self.invoke(
            ROOT / "lib/check_quality.py", "go", f"--checkout={self.checkout}"
        )

    def coverage(self, minimum):
        return self.invoke(
            ROOT / "actions/run-go-coverage/run.py", f"--minimum={minimum}"
        )

    def test_quality_rejects_unformatted_source_and_stale_module_without_edits(self):
        source = self.module / "absolute.go"
        formatted = source.read_text()
        messy = formatted.replace("func Absolute", "func    Absolute")
        source.write_text(messy)
        result = self.quality()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("absolute.go", result.stderr)
        self.assertEqual(source.read_text(), messy)

        source.write_text(formatted)
        mod = self.module / "go.mod"
        stale = mod.read_text() + "\nrequire example.org/unused v1.0.0\n"
        mod.write_text(stale)
        result = self.quality()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("example.org/unused", result.stdout)
        self.assertEqual(mod.read_text(), stale)

    def test_insufficient_coverage_still_publishes_the_measured_result(self):
        result = self.coverage("66.8")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("66.7% is below 66.8%", result.stderr)
        self.assertIn("66.7%", self.summary.read_text())
        self.assertIn("coverage=66.7", self.output.read_text().splitlines())

    def test_failed_tests_do_not_publish_partial_coverage(self):
        test = self.module / "absolute_test.go"
        test.write_text(test.read_text().replace("got != 1", "got != 2"))
        result = self.coverage("")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("FAIL: TestNegative", result.stdout)
        self.assertFalse(self.output.exists())
        self.assertFalse(self.summary.exists())

    def test_rejects_invalid_threshold_before_running_tests(self):
        result = self.coverage("NaN")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("minimum percentage", result.stderr)
        self.assertFalse(self.output.exists())
