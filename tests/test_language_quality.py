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

with open(os.environ["QUALITY_LOG"], "a") as log:
    print(json.dumps([os.getcwd(), sys.argv[1:]]), file=log)
if sys.argv[1] == os.environ.get("QUALITY_FAIL"):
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
