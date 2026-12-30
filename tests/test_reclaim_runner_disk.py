"""Exercise toolchain cleanup on an isolated directory tree."""

import os
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

ACTION = Path(__file__).resolve().parents[1] / "actions/reclaim-runner-disk/reclaim.sh"
TOOL_PATHS = {
    "dotnet": "/usr/share/dotnet",
    "android": "/usr/local/lib/android/sdk",
    "haskell": "/usr/local/.ghcup",
}


class ReclaimRunnerDisk(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.paths = {
            tool: self.root / path.lstrip("/") for tool, path in TOOL_PATHS.items()
        }
        sudo = self.root / "sudo"
        sudo.write_text("""#!/bin/bash
set -eu
[[ "$1" == -n && "${@: -1}" == "$RECLAIM_TEST_ROOT/"* ]] || exit 2
shift
exec "$@"
""")
        sudo.chmod(0o755)

    def reclaim(self):
        script = ACTION.read_text()
        for tool, path in TOOL_PATHS.items():
            script = script.replace(path, shlex.quote(str(self.paths[tool])))
        env = dict(
            os.environ,
            PATH=str(self.root) + os.pathsep + os.environ["PATH"],
            RECLAIM_TEST_ROOT=str(self.root),
        )
        return subprocess.run(
            ["bash", "-c", script],
            env=env,
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=5,
        )

    def test_reclaims_toolchains_and_reports_filesystem_change(self):
        for path in self.paths.values():
            path.mkdir(parents=True)
            (path / "tool").write_bytes(b"tool" * 1024)
        unrelated = self.paths["android"].parent / "unrelated"
        unrelated.write_text("keep")

        result = self.reclaim()

        self.assertEqual(result.returncode, 0, result.stderr)
        metrics = dict(line.split("=", 1) for line in result.stdout.splitlines())
        for tool, path in self.paths.items():
            self.assertFalse(path.exists())
            self.assertGreater(int(metrics[f"{tool}_allocated_bytes"]), 0)
        self.assertEqual(unrelated.read_text(), "keep")
        self.assertEqual(
            int(metrics["runner_disk_available_delta_bytes"]),
            int(metrics["runner_disk_after_bytes"])
            - int(metrics["runner_disk_before_bytes"]),
        )

    def test_missing_toolchains_are_a_noop(self):
        result = self.reclaim()

        self.assertEqual(result.returncode, 0, result.stderr)
        for tool in self.paths:
            self.assertIn(f"{tool}_allocated_bytes=0\n", result.stdout)

    def test_refuses_to_follow_a_toolchain_symlink(self):
        target = self.root / "unrelated"
        target.mkdir()
        haskell = self.paths["haskell"]
        haskell.parent.mkdir(parents=True)
        haskell.symlink_to(target, target_is_directory=True)

        result = self.reclaim()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Expected a directory", result.stderr)
        self.assertTrue(haskell.is_symlink())
        self.assertTrue(target.is_dir())
