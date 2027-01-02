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

    def measure(self):
        return self.invoke(ROOT / "lib/go_coverage.py", "run")

    def report(self, profile, minimum=""):
        return self.invoke(
            ROOT / "lib/go_coverage.py",
            "report",
            f"--profile={profile}",
            f"--minimum={minimum}",
        )

    def test_formatting_stays_in_the_module_and_checks_other_platforms(self):
        nested = self.module / "tools" / "nested"
        nested.mkdir(parents=True)
        (nested / "go.mod").write_text("module example.org/nested\n")
        vendor = self.module / "vendor" / "example.org" / "dependency"
        vendor.mkdir(parents=True)
        for root in (nested, vendor):
            (root / "dirty.go").write_text("package    unrelated\n")

        result = self.quality()
        self.assertEqual(result.returncode, 0, result.stderr)
        platform = self.module / "tools" / "example_windows.go"
        platform.write_text("package    tools\n")
        result = self.quality()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(platform.name, result.stderr)
        self.assertNotIn("dirty.go", result.stderr)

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

    def test_report_reuses_one_profile_and_publishes_before_enforcing_minimum(self):
        result = self.measure()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.summary.exists())
        (output,) = self.output.read_text().splitlines()
        profile = Path(output.removeprefix("profile="))
        self.assertTrue(profile.is_absolute())
        original = profile.read_bytes()
        self.output.unlink()

        # A second test invocation would now fail.
        test = self.module / "absolute_test.go"
        test.write_text(test.read_text().replace("got != 1", "got != 2"))
        result = self.report(profile, "66.7")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.output.read_text(), "coverage=66.7\n")
        self.assertIn("66.7%", self.summary.read_text())
        self.output.unlink()
        self.summary.unlink()

        result = self.report(profile, "66.8")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("66.7% is below 66.8%", result.stderr)
        self.assertIn("66.7%", self.summary.read_text())
        self.assertIn("coverage=66.7", self.output.read_text().splitlines())
        self.assertEqual(profile.read_bytes(), original)

    def test_failed_tests_do_not_publish_partial_coverage(self):
        test = self.module / "absolute_test.go"
        test.write_text(test.read_text().replace("got != 1", "got != 2"))
        result = self.measure()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("FAIL: TestNegative", result.stdout)
        self.assertFalse(self.output.exists())
        self.assertFalse(self.summary.exists())

    def test_rejects_invalid_threshold_before_reading_the_profile(self):
        result = self.report("missing.out", "NaN")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("minimum percentage", result.stderr)
        self.assertFalse(self.output.exists())
        self.assertFalse(self.summary.exists())

    def test_report_resolves_imported_profiles_within_the_selected_module(self):
        result = self.measure()
        self.assertEqual(result.returncode, 0, result.stderr)
        source = Path(self.output.read_text().strip().removeprefix("profile="))
        self.output.unlink()
        profile = self.module / "coverage.out"
        shutil.copyfile(source, profile)
        result = self.report(profile.name)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.output.read_text(), "coverage=66.7\n")
        profile.rename(self.checkout / profile.name)
        result = self.report("../coverage.out")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("module-relative", result.stderr)

    def test_report_requires_a_measured_profile(self):
        profile = self.module / "coverage.out"
        profile.write_text("mode: count\n")
        result = self.report(profile.name)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("No Go functions", result.stderr)
        self.assertFalse(self.summary.exists())
        self.assertFalse(self.output.exists())
