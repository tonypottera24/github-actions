import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ENTRYPOINT = Path(__file__).resolve().parents[1] / "lib" / "check_quality.py"
TOOL = """#!/usr/bin/env python3
import json
import os
import sys

args = sys.argv[1:]
entry = [os.getcwd(), args]
phase = args[0]
if os.path.basename(sys.argv[0]) == "terraform":
    entry.extend([os.environ.get("TF_DATA_DIR"), os.environ["TF_PLUGIN_CACHE_DIR"]])
    if args[0].startswith("-chdir="):
        phase = args[1] if args[0] == "-chdir=." else None
with open(os.environ["QUALITY_LOG"], "a") as log:
    print(json.dumps(entry), file=log)
if phase == "init" and os.environ.get("QUALITY_FAIL") == "timeout":
    import time
    time.sleep(5)
if phase == os.environ.get("QUALITY_FAIL"):
    raise SystemExit(17)
"""


class QualityContracts(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.checkout = self.root / "checkout"
        self.project = self.checkout / "test project"
        self.project.mkdir(parents=True)
        self.log = self.root / "commands.jsonl"
        self.tools = self.root / "bin"
        self.tools.mkdir()
        self.install_tool(self.tools / "cargo")
        self.install_tool(self.project / ".venv" / "bin" / "ruff")
        (self.project / "Cargo.toml").write_text("[workspace]\n")
        self.env = dict(
            os.environ,
            QUALITY_FAIL="",
            QUALITY_LOG=str(self.log),
            PATH=str(self.tools) + os.pathsep + os.environ["PATH"],
        )

    def install_tool(self, executable):
        executable.parent.mkdir(parents=True, exist_ok=True)
        executable.write_text(TOOL)
        executable.chmod(0o755)

    def invoke(self, language, *options):
        return subprocess.run(
            [
                sys.executable,
                "-I",
                str(ENTRYPOINT),
                language,
                f"--checkout={self.checkout}",
                f"--directory={self.project.name}",
                *options,
            ],
            env=self.env,
            capture_output=True,
            text=True,
        )

    def commands(self):
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertTrue(all(cwd == str(self.project.resolve()) for cwd, _ in calls))
        return [args for _, args in calls]

    def terraform_project(self):
        self.install_tool(self.tools / "terraform")
        for name in (".", "nested", "other root"):
            folder = self.project / name
            folder.mkdir(exist_ok=True)
            (folder / "main.tf").touch()
        self.env["TF_PLUGIN_CACHE_DIR"] = str(self.root / "providers")
        self.env["GITHUB_STEP_SUMMARY"] = str(self.root / "summary")

    def test_terraform_isolates_roots_and_reports_all_phases(self):
        self.terraform_project()
        result = self.invoke(
            "terraform",
            '--roots=[".", "nested", "other root"]',
            '--skip-tests=["nested"]',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(calls[0][1], ["fmt", "-check", "-recursive"])
        expected = []
        for root in (".", "nested", "other root"):
            expected.append(
                [f"-chdir={root}", "init", "-backend=false", "-lockfile=readonly"]
            )
            expected.append([f"-chdir={root}", "validate"])
            if root != "nested":
                expected.append([f"-chdir={root}", "test"])
        self.assertEqual([entry[1] for entry in calls[1:]], expected)
        self.assertEqual(len({entry[2] for entry in calls[1:]}), 3)
        for cwd, _, data, cache in calls[1:]:
            self.assertEqual(cwd, str(self.project.resolve()))
            self.assertFalse(Path(data).exists())
            self.assertEqual(cache, self.env["TF_PLUGIN_CACHE_DIR"])
        summary = Path(self.env["GITHUB_STEP_SUMMARY"]).read_text()
        self.assertIn("| repository | fmt | 0 |", summary)
        self.assertIn("| other root | test | 0 |", summary)

    def test_terraform_rejects_invalid_selection_before_running_tools(self):
        self.terraform_project()
        (self.project / "outside").symlink_to(self.root, target_is_directory=True)
        (self.project / "empty").mkdir()
        for option in (
            "--roots=[]",
            '--roots=[".", "outside"]',
            '--roots=["nested", "./nested"]',
            '--roots=["empty"]',
            '--skip-tests=["missing"]',
            "--root-timeout-seconds=-1",
        ):
            with self.subTest(option=option):
                result = self.invoke("terraform", option)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.log.exists())

    def test_terraform_retains_failures_and_finishes_other_roots(self):
        self.terraform_project()
        for phase in ("fmt", "init", "validate", "test"):
            with self.subTest(phase=phase):
                self.log.unlink(missing_ok=True)
                self.env["QUALITY_FAIL"] = phase
                result = self.invoke("terraform", '--roots=[".", "nested"]')
                self.assertEqual(result.returncode, 17, result.stderr)
                self.assertIn("| nested | test | 0 |", result.stdout)
                if phase in ("init", "validate"):
                    self.assertNotIn("| . | test |", result.stdout)
                if phase == "init":
                    self.assertNotIn("| . | validate |", result.stdout)

    def test_terraform_cache_preparation_only_initializes_and_propagates_failure(self):
        self.terraform_project()
        self.env["QUALITY_FAIL"] = "init"
        result = self.invoke(
            "terraform", '--roots=[".", "nested"]', "--mode=warm-cache"
        )
        self.assertEqual(result.returncode, 17, result.stderr)
        calls = [json.loads(line)[1] for line in self.log.read_text().splitlines()]
        self.assertEqual(
            calls,
            [
                [f"-chdir={root}", "init", "-backend=false", "-lockfile=readonly"]
                for root in (".", "nested")
            ],
        )

    def test_terraform_deadline_stops_one_root_and_preserves_the_next(self):
        self.terraform_project()
        self.env["QUALITY_FAIL"] = "timeout"
        result = self.invoke(
            "terraform", '--roots=[".", "nested"]', "--root-timeout-seconds=1"
        )
        self.assertEqual(result.returncode, 124, result.stderr)
        self.assertIn("| . | init | 124 |", result.stdout)
        self.assertIn("| nested | test | 0 |", result.stdout)

    def test_python_checks_both_with_the_selected_venv_and_targets(self):
        (self.project / "source files").mkdir()
        result = self.invoke(
            "python",
            "--ruff-executable=.venv/bin/ruff",
            '--targets=["source files"]',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.commands(),
            [
                ["format", "--check", "--force-exclude", "--", "source files"],
                ["check", "--force-exclude", "--", "source files"],
            ],
        )

    def test_python_rejects_empty_or_outside_targets(self):
        (self.project / "outside").symlink_to(self.root, target_is_directory=True)
        for targets in ("[]", '["outside"]'):
            with self.subTest(targets=targets):
                result = self.invoke("python", f"--targets={targets}")
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.log.exists())

    def test_rust_defaults_to_workspace_formatting_and_locked_clippy(self):
        result = self.invoke("rust")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.commands(),
            [
                ["fmt", "--all", "--", "--check"],
                [
                    "clippy",
                    "--locked",
                    "--workspace",
                    "--all-targets",
                    "--",
                    "-D",
                    "warnings",
                ],
            ],
        )

    def test_split_rust_checks_preserve_scope_and_failure_status(self):
        result = self.invoke("rust", "--checks=format", "--format-all=false")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.env["QUALITY_FAIL"] = "clippy"
        result = self.invoke(
            "rust",
            "--checks=lint",
            '--clippy-arguments=["--all-targets", "--features", "feature-a,feature-b"]',
        )
        self.assertEqual(result.returncode, 17, result.stderr)
        self.assertEqual(
            self.commands(),
            [
                ["fmt", "--", "--check"],
                [
                    "clippy",
                    "--locked",
                    "--all-targets",
                    "--features",
                    "feature-a,feature-b",
                    "--",
                    "-D",
                    "warnings",
                ],
            ],
        )

    def test_clippy_selection_rejects_flags_that_change_the_check(self):
        for arguments in ('["--fix"]', '["--", "--cap-lints=allow"]'):
            with self.subTest(arguments=arguments):
                result = self.invoke("rust", f"--clippy-arguments={arguments}")
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()
