import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import llvm_coverage as coverage


class LLVMCoverageTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.workspace = Path(scratch.name).resolve()
        self.profile = self.write("test,one.profraw", b"raw")
        self.object = self.write("bin", b"instrumented")
        self.manifest = self.workspace / "inputs.json"
        self.entries = {
            "version": 1,
            "profiles": {self.profile.name: hashlib.sha256(b"raw").hexdigest()},
            "objects": {self.object.name: hashlib.sha256(b"instrumented").hexdigest()},
        }
        self.manifest.write_text(json.dumps(self.entries))
        for name in ("llvm-profdata", "llvm-cov"):
            tool = self.write(f"llvm/{name}", b"tool")
            tool.chmod(0o755)
        self.output = self.workspace / "report"

    def write(self, path, data):
        file = self.workspace / path
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_bytes(data)
        return file

    def run_coverage(self, **options):
        return coverage.run(
            self.workspace, Path("inputs.json"), Path("llvm"), Path("report"), **options
        )

    def test_merge_uses_all_declared_objects_and_native_exports(self):
        other = self.write("z-mapping", b"mapping")
        self.entries["objects"][other.name] = hashlib.sha256(b"mapping").hexdigest()
        self.manifest.write_text(json.dumps(self.entries))
        commands = []

        def execute(args, **kwargs):
            commands.append([str(x) for x in args])
            if args[1] == "merge":
                listing = Path(args[args.index("--input-files") + 1])
                self.assertEqual(listing.read_text(), f"1,{self.profile}\n")
                Path(args[-1]).write_bytes(b"indexed profile")
            elif args[1] == "show":
                directory = Path(
                    next(
                        x.split("=", 1)[1]
                        for x in map(str, args)
                        if x.startswith("-output-dir=")
                    )
                )
                directory.mkdir()
                (directory / "index.html").write_text("Coverage")
            else:
                kwargs["stdout"].write(b"report")

        with patch.object(coverage.subprocess, "run", side_effect=execute):
            self.assertEqual(self.run_coverage(), self.output)
        self.assertIn("--failure-mode=any", commands[0])
        self.assertEqual(
            [command[1] for command in commands], ["merge", "export", "report", "show"]
        )
        for command in commands[1:]:
            self.assertIn(str(self.object), command)
            self.assertIn(f"-object={other}", command)
        self.assertEqual(
            {p.name for p in self.output.iterdir()},
            {"coverage.profdata", "coverage.txt", "summary.json", "html"},
        )

    def test_profile_only_uses_no_report_tools(self):
        (self.workspace / "llvm/llvm-cov").unlink()

        def execute(args, **kwargs):
            self.assertEqual(args[1], "merge")
            Path(args[-1]).write_bytes(b"indexed profile")

        with patch.object(coverage.subprocess, "run", side_effect=execute) as command:
            self.assertEqual(self.run_coverage(export_reports=False), self.output)
            command.assert_called_once()
        self.assertEqual([p.name for p in self.output.iterdir()], ["coverage.profdata"])

    def test_missing_or_modified_inputs_fail_before_llvm_runs(self):
        for change, message in (
            ("modify", "digest differs"),
            ("remove", "Missing coverage input"),
        ):
            with (
                self.subTest(change=change),
                patch.object(coverage.subprocess, "run") as command,
            ):
                self.write(self.profile.name, b"modified")
                if change == "remove":
                    self.profile.unlink()
                with self.assertRaisesRegex(ValueError, message):
                    self.run_coverage()
                command.assert_not_called()
                self.assertFalse(self.output.exists())

    def test_paths_cannot_escape_or_alias_coverage_inputs(self):
        (self.workspace / "alias").symlink_to(self.profile)
        sha256 = self.entries["profiles"][self.profile.name]
        for entries in (
            {"../outside": sha256},
            {"alias": sha256},
            {self.profile.name: sha256, "./" + self.profile.name: sha256},
        ):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                coverage.verified_files(self.workspace, entries)

    def test_duplicate_manifest_keys_are_rejected(self):
        self.manifest.write_text(
            '{"version": 1, "profiles": {}, "profiles": {}, "objects": {}}'
        )
        with self.assertRaisesRegex(ValueError, "Duplicate manifest key: profiles"):
            self.run_coverage()

    def test_existing_reports_are_preserved(self):
        previous = self.write("report/summary.json", b"previous")
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.run_coverage()
        self.assertEqual(previous.read_bytes(), b"previous")

    def test_tool_failure_exposes_no_partial_report(self):
        def execute(args, **kwargs):
            if args[1] == "merge":
                Path(args[-1]).write_bytes(b"partial")
            else:
                raise subprocess.CalledProcessError(1, args)

        with patch.object(coverage.subprocess, "run", side_effect=execute):
            with self.assertRaises(subprocess.CalledProcessError):
                self.run_coverage()
        self.assertFalse(self.output.exists())
