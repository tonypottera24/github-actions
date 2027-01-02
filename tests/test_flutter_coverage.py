import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lib.flutter_coverage_report import render_summary

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "actions/setup-flutter/setup.py"
COVERAGE = ROOT / "lib/flutter_coverage.py"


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


class FlutterActions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.checkout = root / "checkout"
        self.directory = self.checkout / "sample app"
        shutil.copytree(ROOT / ".github/fixtures/run-flutter-coverage", self.directory)
        self.output = root / "output"
        self.summary = root / "summary"
        self.temp = root / "temp"
        self.temp.mkdir()
        self.commands = root / "commands"
        self.env = dict(
            os.environ,
            GITHUB_WORKSPACE=str(self.checkout),
            GITHUB_OUTPUT=str(self.output),
            GITHUB_STEP_SUMMARY=str(self.summary),
            RUNNER_TEMP=str(self.temp),
            PATH=str(root),
            LOG=str(self.commands),
        )
        # Exercise the isolated Python entry points with observable CLI calls.
        for name in ("dart", "flutter"):
            tool = root / name
            tool.write_text(
                f"#!{sys.executable}\n"
                + """
import os, sys, json
from pathlib import Path
with open(os.environ["LOG"], "a") as log:
    print(json.dumps([Path.cwd().name, Path(sys.argv[0]).name, *sys.argv[1:]]), file=log)
if "--version" in sys.argv:
    print(json.dumps({"frameworkVersion": os.environ["VERSION"]}))
if Path(sys.argv[0]).name == "flutter" and "test" in sys.argv:
    Path(sys.argv[sys.argv.index("--coverage-path")+1]).write_text(
        "SF:lib/main.dart\\nDA:1,1\\nend_of_record\\n")
if os.environ.get("FAIL") in sys.argv:
    sys.exit(47)
"""
            )
            tool.chmod(0o755)

    def invoke(self, *args, **env):
        return subprocess.run(
            [sys.executable, "-I", *args],
            cwd=self.checkout,
            env=self.env | env,
            text=True,
            capture_output=True,
        )

    def project(self, script, operation, *args, **env):
        return self.invoke(
            script, operation, *args, f"--directory={self.directory.name}", **env
        )

    def test_setup_checks_the_version_and_lockfile_without_resolving_packages(self):
        result = self.project(SETUP, "prepare", "--cache-mode=restore-only")
        self.assertEqual(result.returncode, 0, result.stderr)
        version = json.loads((self.directory / ".fvmrc").read_text())["flutter"]
        self.assertEqual(self.output.read_text(), f"version={version}\n")
        self.assertFalse(self.commands.exists())
        result = self.project(SETUP, "verify", VERSION=version)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.project(SETUP, "verify", VERSION="0.0.0")
        self.assertIn("does not match", result.stderr)
        (self.directory / ".fvmrc").write_text('{"flutter":"stable"}')
        self.assertIn("exact stable", self.project(SETUP, "prepare").stderr)
        (self.directory / "pubspec.lock").unlink()
        self.assertIn("pubspec.lock", self.project(SETUP, "prepare").stderr)

    def test_quality_checks_sources_and_propagates_both_failures(self):
        (self.directory / "integration_test").mkdir()
        (self.directory / "build").mkdir()
        for fail in ("format", "analyze"):
            with self.subTest(fail=fail):
                result = self.project(
                    ROOT / "lib/check_quality.py",
                    "flutter",
                    f"--checkout={self.checkout}",
                    FAIL=fail,
                )
                self.assertEqual(result.returncode, 47, result.stderr)
                calls = [
                    json.loads(line) for line in self.commands.read_text().splitlines()
                ]
                self.commands.unlink()
                self.assertEqual(
                    calls[0],
                    [
                        self.directory.name,
                        "dart",
                        "format",
                        "--output=none",
                        "--set-exit-if-changed",
                        "lib",
                        "test",
                        "integration_test",
                    ],
                )
                self.assertEqual(
                    calls[1:],
                    [
                        [
                            self.directory.name,
                            "flutter",
                            "--no-version-check",
                            "analyze",
                            "--no-pub",
                        ]
                    ]
                    if fail == "analyze"
                    else [],
                )

    def test_report_reuses_lcov_without_the_sdk_or_another_test(self):
        result = self.project(COVERAGE, "run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.summary.exists())
        source = Path(self.output.read_text().strip().removeprefix("lcov="))
        self.assertTrue(source.is_relative_to(self.temp))
        self.assertEqual(
            json.loads(self.commands.read_text()),
            [
                self.directory.name,
                "flutter",
                "--no-version-check",
                "test",
                "--no-pub",
                "--branch-coverage",
                "--coverage-path",
                str(source),
            ],
        )
        data = source.read_bytes()
        reports = []
        for _ in range(2):
            self.output.unlink()
            result = self.invoke(COVERAGE, "report", f"--lcov={source}", PATH="")
            self.assertEqual(result.returncode, 0, result.stderr)
            reports.append(
                Path(self.output.read_text().strip().removeprefix("summary="))
            )
        self.assertNotEqual(*reports)
        self.assertEqual(reports[0].read_text(), reports[1].read_text())
        self.assertEqual(self.summary.read_text(), 2 * reports[0].read_text())
        self.assertIn("100.00%", reports[0].read_text())
        self.assertEqual(source.read_bytes(), data)

    def test_failed_tests_do_not_export_partial_results(self):
        result = self.project(COVERAGE, "run", FAIL="test")
        self.assertEqual(result.returncode, 47, result.stderr)
        self.assertFalse(self.output.exists())
        self.assertFalse(self.summary.exists())

    def test_report_validates_imported_data_before_publication(self):
        imported = self.checkout / "coverage.info"
        imported.write_text("SF:broken.dart\nDA:1,1\n")
        for name in ("missing.info", imported.name, "../coverage.info", str(imported)):
            with self.subTest(name=name):
                result = self.invoke(COVERAGE, "report", f"--lcov={name}")
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.output.exists())
                self.assertFalse(self.summary.exists())
        imported.write_text("SF:main.dart\nDA:1,0\nend_of_record\n")
        result = self.invoke(COVERAGE, "report", f"--lcov={imported.name}")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("| Lines | 0 | 1 | 0.00% |", self.summary.read_text())
