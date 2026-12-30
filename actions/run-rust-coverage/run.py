"""Run or summarize an existing Rust coverage suite."""

import argparse
import json
import subprocess
from pathlib import Path

from rust_coverage_report import publish_summary, report_command


def inside(parent, path):
    if path.is_absolute():
        raise ValueError(f"Coverage path must be relative to {parent}")
    resolved = (parent / path).resolve(strict=True)
    if not resolved.is_relative_to(parent):
        raise ValueError(f"Coverage path escapes {parent}")
    return resolved


def run(workspace, mode, arguments, script):
    if not isinstance(arguments, list) or not all(
        isinstance(argument, str) for argument in arguments
    ):
        raise ValueError("Coverage arguments must be a JSON array of strings")
    if mode == "script":
        if not script or not (path := inside(workspace, Path(script))).is_file():
            raise ValueError(
                "Script mode requires a validation script in the workspace"
            )
        subprocess.run(["bash", str(path), *arguments], cwd=workspace, check=True)
    elif script or (mode == "report" and arguments):
        raise ValueError(
            "Use script and arguments only in their selected coverage mode"
        )
    elif mode == "tests":
        # --no-report retains build outputs and existing counters. Discard
        # counters before the run while keeping reusable compiled dependencies.
        subprocess.run(
            ["cargo", "llvm-cov", "clean", "--profraw-only", "--locked"],
            cwd=workspace,
            check=True,
        )
        subprocess.run(
            ["cargo", "llvm-cov", "--locked", "--no-report", *arguments],
            cwd=workspace,
            check=True,
        )
    summary = subprocess.check_output(
        report_command("--summary-only"), cwd=workspace, text=True
    )
    publish_summary(f"### Rust test coverage\n\n```text\n{summary.rstrip()}\n```\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", required=True, type=Path)
    parser.add_argument("--workspace", default=Path("."), type=Path)
    parser.add_argument(
        "--mode", choices=("tests", "script", "report"), default="tests"
    )
    parser.add_argument("--arguments", default="[]", type=json.loads)
    parser.add_argument("--script", default="")
    args = parser.parse_args()
    try:
        run(
            inside(args.checkout.resolve(strict=True), args.workspace),
            args.mode,
            args.arguments,
            args.script,
        )
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)


if __name__ == "__main__":
    main()
