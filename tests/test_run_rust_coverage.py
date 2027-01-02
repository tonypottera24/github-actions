import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lib import rust_coverage_summary as report

sys.path.insert(0, str(Path(__file__).parents[1] / "actions/run-rust-coverage"))
import run as coverage


class CoverageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.workspace = Path(folder.name).resolve()
        self.summary = self.workspace / "step-summary"
        env = patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(self.summary))
        env.start()
        self.addCleanup(env.stop)
        self.counts = {
            "lines": {"count": 3, "covered": 2},
            "functions": {"count": 1, "covered": 1},
        }
        self.export = {
            "type": "llvm.coverage.json.export",
            "data": [{"totals": self.counts, "files": []}],
        }
        self.results = self.workspace / "coverage/summary.json"

    def publish(self, data=None, policy=None, **kwargs):
        return report.publish(
            self.workspace, data or self.export, policy, "a" * 40, **kwargs
        )

    def test_run_captures_one_locked_suite_without_publishing(self):
        def cargo(args, **kwargs):
            if args[2] == "report":
                kwargs["stdout"].write(json.dumps(self.export).encode())

        with patch.object(coverage.subprocess, "run", side_effect=cargo) as invoke:
            measurement = coverage.run(
                self.workspace, ["--workspace", "--all-targets"], "profiles"
            )
        commands = [call.args[0] for call in invoke.call_args_list]
        self.assertEqual(
            commands[0], ["cargo", "llvm-cov", "clean", "--profraw-only", "--locked"]
        )
        self.assertEqual(
            commands[1],
            [
                "cargo",
                "llvm-cov",
                "--locked",
                "--no-report",
                "--workspace",
                "--all-targets",
            ],
        )
        self.assertEqual(
            commands[2],
            ["cargo", "llvm-cov", "report", "--locked", "--json", "--summary-only"],
        )
        self.assertFalse(self.summary.exists())
        self.assertEqual(self.publish(json.loads(measurement.read_text())), 0)
        self.assertIn("66.67% | —", self.summary.read_text())

    def test_test_failure_removes_the_stale_measurement(self):
        old = self.workspace / "target/rust-coverage/measurement.json"
        old.parent.mkdir(parents=True)
        old.write_text("{}")
        with patch.object(
            coverage.subprocess,
            "run",
            side_effect=[None, subprocess.CalledProcessError(9, "cargo")],
        ) as invoke:
            with self.assertRaises(subprocess.CalledProcessError) as failure:
                coverage.run(self.workspace, [], "all")
        self.assertNotIn("--profraw-only", invoke.call_args_list[0].args[0])
        self.assertEqual(failure.exception.returncode, 9)
        self.assertFalse(old.exists())
        self.assertFalse(self.summary.exists())

    def test_workspace_and_measurements_must_stay_in_the_checkout(self):
        with self.assertRaisesRegex(ValueError, "escapes"):
            coverage.inside(self.workspace, Path(".."))
        folder = self.workspace / "inner"
        folder.mkdir()
        (self.workspace / "outside.json").write_text("{}")
        (folder / "report.json").symlink_to(self.workspace / "outside.json")
        with self.assertRaisesRegex(ValueError, "inside the checkout"):
            report.read_input(folder, "report.json")

    def test_below_minimum_after_rounding_still_fails_with_evidence(self):
        self.assertEqual(
            self.publish(floors={"min_lines": 66.67}, scope_note="Measured once."), 1
        )
        self.assertIn("Measured once.", self.summary.read_text())
        self.assertIn("FAILED:", self.summary.read_text())
        self.assertEqual(
            self.summary.read_text(), self.results.with_suffix(".md").read_text()
        )
        self.assertTrue(json.loads(self.results.read_text())["errors"])

    def test_single_file_gate_requires_one_exact_nonempty_source(self):
        source = "src/driver.rs"
        files = self.export["data"][0]["files"]
        files.append({"filename": "/runner/src/other.rs", "summary": self.counts})
        with self.assertRaisesRegex(ValueError, "exactly one"):
            self.publish(source=source)
        files.append(
            {
                "filename": "/runner/" + source,
                "summary": {**self.counts, "lines": {"count": 2, "covered": 2}},
            }
        )
        self.assertEqual(self.publish(source=source, floors={"min_lines": 100}), 0)
        files.append({"filename": source, "summary": self.counts})
        with self.assertRaisesRegex(ValueError, "exactly one"):
            self.publish(source=source)
        files.pop()
        files[-1]["summary"]["lines"] = {"covered": 0, "count": 0}
        with self.assertRaisesRegex(ValueError, "no lines"):
            self.publish(source=source)

    def test_stages_use_their_own_files_and_revision(self):
        data = {
            "version": 1,
            "suite": "integration",
            "revision": "a" * 40,
            "files": {
                "unit": [{"path": "src/lib.rs", **self.counts}],
                "combined": [
                    {"path": "src/lib.rs", **self.counts},
                    {
                        "path": "src/other.rs",
                        "lines": {"count": 1, "covered": 0},
                        "functions": {"count": 1, "covered": 0},
                    },
                ],
            },
        }
        gates = [
            {"name": "overall", "stage": "unit", "patterns": ["**"], "min_lines": 60},
            {
                "name": "library",
                "stage": "combined",
                "patterns": ["src/lib.rs"],
                "min_functions": 100,
            },
        ]
        policy = {"version": 1, "suite": "integration", "gates": gates}
        self.assertEqual(self.publish(data, policy), 0)
        gates[1]["patterns"] = ["**"]
        self.assertEqual(self.publish(data, policy), 1)
        self.assertEqual(
            json.loads(self.results.read_text())["errors"],
            ["library functions: 50.00% is below 100%"],
        )
        gates.pop()
        with self.assertRaisesRegex(ValueError, "every measured stage"):
            self.publish(data, policy)
        data["revision"] = "b" * 40
        with self.assertRaisesRegex(ValueError, "revision"):
            self.publish(data, policy)

    def test_invalid_counters_and_minimums_are_rejected(self):
        for value in (-1, True, 4):
            self.counts["lines"]["covered"] = value
            with self.assertRaisesRegex(ValueError, "counters"):
                self.publish()
        for value in (-1, True, 101, 99.999, float("nan")):
            with self.assertRaises(ValueError):
                report.minimum(value)
