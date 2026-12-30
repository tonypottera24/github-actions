import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "actions/run-rust-coverage"))
import run as coverage


class RunCoverageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.workspace = Path(folder.name).resolve()

    def test_cargo_suite_cleans_counters_and_forwards_test_options(self):
        with (
            patch.object(coverage.subprocess, "run") as run,
            patch.object(
                coverage.subprocess, "check_output", return_value="line coverage"
            ) as report,
            patch.object(coverage, "publish_summary") as publish,
        ):
            coverage.run(self.workspace, "tests", ["--workspace", "--all-targets"], "")
        self.assertEqual(
            [call.args[0] for call in run.call_args_list],
            [
                ["cargo", "llvm-cov", "clean", "--profraw-only", "--locked"],
                [
                    "cargo",
                    "llvm-cov",
                    "--locked",
                    "--no-report",
                    "--workspace",
                    "--all-targets",
                ],
            ],
        )
        report.assert_called_once_with(
            ["cargo", "llvm-cov", "report", "--summary-only", "--locked"],
            cwd=self.workspace,
            text=True,
        )
        self.assertIn("line coverage", publish.call_args.args[0])

    def test_repository_validator_receives_arguments_once(self):
        script = self.workspace / "validate.sh"
        script.touch()
        with (
            patch.object(coverage.subprocess, "run") as run,
            patch.object(
                coverage.subprocess, "check_output", return_value="line coverage"
            ),
            patch.object(coverage, "publish_summary"),
        ):
            coverage.run(self.workspace, "script", ["ci"], "validate.sh")
        run.assert_called_once_with(
            ["bash", str(script), "ci"], cwd=self.workspace, check=True
        )

    def test_report_mode_uses_existing_profiles(self):
        with (
            patch.object(coverage.subprocess, "run") as run,
            patch.object(
                coverage.subprocess, "check_output", return_value="line coverage"
            ) as report,
            patch.object(coverage, "publish_summary"),
        ):
            coverage.run(self.workspace, "report", [], "")
        run.assert_not_called()
        report.assert_called_once()

    def test_failed_validation_does_not_publish_a_report(self):
        script = self.workspace / "validate.sh"
        script.touch()
        with (
            patch.object(
                coverage.subprocess,
                "run",
                side_effect=subprocess.CalledProcessError(9, "bash"),
            ),
            patch.object(coverage.subprocess, "check_output") as report,
        ):
            with self.assertRaises(subprocess.CalledProcessError) as failure:
                coverage.run(self.workspace, "script", [], "validate.sh")
        self.assertEqual(failure.exception.returncode, 9)
        report.assert_not_called()

    def test_workspace_cannot_escape_checkout(self):
        with self.assertRaisesRegex(ValueError, "escapes"):
            coverage.inside(self.workspace, Path(".."))
