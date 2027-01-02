"""Measure a prepared Flutter project or report existing LCOV data."""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.check_quality import contained_path
from lib.coverage_report import append_step_summary
from lib.flutter_coverage_report import render_summary


def measure(directory, temp):
    if not (directory / "pubspec.yaml").is_file():
        raise ValueError("Select a Flutter project containing pubspec.yaml")
    lcov = Path(tempfile.mkdtemp(prefix="flutter-coverage-", dir=temp)) / "lcov.info"
    subprocess.run(
        [
            "flutter",
            "--no-version-check",
            "test",
            "--no-pub",
            "--branch-coverage",
            "--coverage-path",
            str(lcov),
        ],
        cwd=directory,
        check=True,
    )
    if lcov.is_symlink() or not lcov.is_file() or not lcov.stat().st_size:
        raise ValueError("Flutter tests did not produce a fresh LCOV file")
    return lcov


def report(checkout, temp, lcov):
    root = temp if lcov.is_absolute() else checkout
    source = (root / lcov).resolve(strict=True)
    if not source.is_relative_to(root) or not source.is_file():
        raise ValueError("Expected runner temp LCOV or a checkout-relative file")
    markdown = render_summary(source.read_text(encoding="utf-8"))
    summary = Path(tempfile.mkdtemp(prefix="flutter-report-", dir=temp)) / "summary.md"
    summary.write_text(markdown, encoding="utf-8")
    append_step_summary(markdown)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    run = commands.add_parser("run")
    run.add_argument("--directory", default=".")
    render = commands.add_parser("report")
    render.add_argument("--lcov", type=Path, required=True)
    args = parser.parse_args()
    try:
        checkout = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
        temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
        if args.operation == "run":
            name, result = (
                "lcov",
                measure(contained_path(checkout, args.directory), temp),
            )
        else:
            name, result = "summary", report(checkout, temp, args.lcov)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print(f"{name}={result}", file=output)
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)
    except (ValueError, OSError) as error:
        parser.exit(1, f"Flutter coverage failed: {error}\n")
