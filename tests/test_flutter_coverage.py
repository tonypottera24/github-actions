import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch

from lib.flutter_coverage_report import render_summary

RUNNER_PATH = (
    Path(__file__).resolve().parents[1] / "actions/run-flutter-coverage/run.py"
)
SPEC = importlib.util.spec_from_file_location("flutter_coverage_runner", RUNNER_PATH)
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


class FlutterCoverageReportTests(unittest.TestCase):
    def test_counts_lines_and_branches_across_files(self):
        report = (
            "SF:lib/main.dart\nDA:1,2\nDA:2,0\nBRDA:2,0,0,-\nBRDA:2,0,1,3\nend_of_record\n"
            "SF:lib/other.dart\nDA:1,1\nBRDA:1,0,0,1\nend_of_record\n"
        )
        summary = render_summary(report)
        self.assertIn("| Lines | 2 | 3 | 66.67% |", summary)
        self.assertIn("| Branches | 2 | 3 | 66.67% |", summary)

    def test_reports_only_measured_metrics(self):
        summary = render_summary("SF:lib/main.dart\nDA:1,1\nend_of_record\n")
        self.assertIn("| Lines | 1 | 1 | 100.00% |", summary)
        self.assertNotIn("| Branches |", summary)

    def test_rejects_empty_or_truncated_reports(self):
        for report in ("", "SF:lib/main.dart\nDA:1,1\n", "DA:1,1\n"):
            with self.subTest(report=report), self.assertRaises(ValueError):
                render_summary(report)


class FlutterCoverageRunnerTests(unittest.TestCase):
    def test_prepare_requires_exact_version_and_lockfile(self):
        with tempfile.TemporaryDirectory() as temporary:
            checkout = Path(temporary).resolve()
            directory = checkout / "app"
            directory.mkdir()
            (directory / "pubspec.yaml").write_text("name: example\n")
            (directory / ".fvmrc").write_text('{"flutter": "3.50.4"}')
            with self.assertRaisesRegex(ValueError, "pubspec.lock"):
                runner.read_project(checkout, Path("app"))
            (directory / "pubspec.lock").write_text("packages: {}\n")
            self.assertEqual(
                runner.read_project(checkout, Path("app")), (directory, "3.50.4")
            )
            (directory / ".fvmrc").write_text('{"flutter": "stable"}')
            with self.assertRaisesRegex(ValueError, "exact stable Flutter version"):
                runner.read_project(checkout, Path("app"))

    def test_dependency_failure_does_not_run_tests_or_publish_coverage(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            failure = subprocess.CalledProcessError(1, "flutter pub get")
            with (
                patch.object(
                    runner.subprocess,
                    "check_output",
                    return_value='{"frameworkVersion":"3.50.4"}',
                ),
                patch.object(runner.subprocess, "run", side_effect=failure) as run,
                patch.object(runner, "append_step_summary") as publish,
                self.assertRaises(subprocess.CalledProcessError),
            ):
                runner.measure(directory, "3.50.4", directory)
            run.assert_called_once_with(
                ["flutter", "--no-version-check", "pub", "get", "--enforce-lockfile"],
                cwd=directory,
                check=True,
            )
            publish.assert_not_called()
            self.assertEqual(list(directory.iterdir()), [])

    def test_failed_test_run_does_not_publish_a_partial_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)

            def run_flutter(command, **kwargs):
                if "test" in command:
                    Path(command[-1]).write_text(
                        "SF:lib/main.dart\nDA:1,1\nend_of_record\n"
                    )
                    raise subprocess.CalledProcessError(1, command)

            with (
                patch.object(
                    runner.subprocess,
                    "check_output",
                    return_value='{"frameworkVersion":"3.50.4"}',
                ),
                patch.object(runner.subprocess, "run", side_effect=run_flutter) as run,
                patch.object(runner, "append_step_summary") as publish,
                self.assertRaises(subprocess.CalledProcessError),
            ):
                runner.measure(directory, "3.50.4", directory)
            self.assertEqual(
                [invocation.args[0][2] for invocation in run.call_args_list],
                ["pub", "test"],
            )
            publish.assert_not_called()
            self.assertFalse(list(directory.glob("*/summary.md")))

    def test_requested_format_failure_stops_before_analysis_and_coverage(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            for name in ("lib", "test", "build"):
                (directory / name).mkdir()
            formatter = [
                "dart",
                "format",
                "--output=none",
                "--set-exit-if-changed",
                "lib",
                "test",
            ]
            failure = subprocess.CalledProcessError(1, formatter)
            with (
                patch.object(
                    runner.subprocess,
                    "check_output",
                    return_value='{"frameworkVersion":"3.50.4"}',
                ),
                patch.object(
                    runner.subprocess, "run", side_effect=[None, failure]
                ) as run,
                patch.object(runner, "append_step_summary") as publish,
                self.assertRaises(subprocess.CalledProcessError),
            ):
                runner.measure(
                    directory, "3.50.4", directory, check_format=True, analyze=True
                )

            self.assertEqual(
                run.call_args_list,
                [
                    call(
                        [
                            "flutter",
                            "--no-version-check",
                            "pub",
                            "get",
                            "--enforce-lockfile",
                        ],
                        cwd=directory,
                        check=True,
                    ),
                    call(formatter, cwd=directory, check=True),
                ],
            )
            publish.assert_not_called()
            self.assertCountEqual(
                [entry.name for entry in directory.iterdir()], ["lib", "test", "build"]
            )

    def test_requested_analysis_failure_stops_before_tests_and_coverage(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            tool = ["flutter", "--no-version-check"]
            failure = subprocess.CalledProcessError(1, "flutter analyze")
            with (
                patch.object(
                    runner.subprocess,
                    "check_output",
                    return_value='{"frameworkVersion":"3.50.4"}',
                ),
                patch.object(
                    runner.subprocess, "run", side_effect=[None, failure]
                ) as run,
                patch.object(runner, "append_step_summary") as publish,
                self.assertRaises(subprocess.CalledProcessError),
            ):
                runner.measure(directory, "3.50.4", directory, analyze=True)

            self.assertEqual(
                run.call_args_list,
                [
                    call(
                        [*tool, "pub", "get", "--enforce-lockfile"],
                        cwd=directory,
                        check=True,
                    ),
                    call([*tool, "analyze", "--no-pub"], cwd=directory, check=True),
                ],
            )
            publish.assert_not_called()
            self.assertEqual(list(directory.iterdir()), [])
