"""Check a locked Flutter project and summarize its test coverage."""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from lib.coverage_report import append_step_summary
from lib.flutter_coverage_report import render_summary


def read_project(checkout, relative_path):
    checkout = checkout.resolve(strict=True)
    directory = (checkout / relative_path).resolve(strict=True)
    if relative_path.is_absolute() or not directory.is_relative_to(checkout):
        raise ValueError(
            "Flutter workspace must be a relative path inside the checkout"
        )
    files = {}
    for name in (".fvmrc", "pubspec.yaml", "pubspec.lock"):
        source = (directory / name).resolve()
        if (
            not source.is_relative_to(directory)
            or not source.is_file()
            or source.stat().st_size == 0
        ):
            raise ValueError(
                f"Flutter workspace requires a nonempty {name} inside the project"
            )
        files[name] = source
    config = json.loads(files[".fvmrc"].read_text(encoding="utf-8"))
    version = config.get("flutter") if isinstance(config, dict) else None
    if not isinstance(version, str) or not re.fullmatch(
        r"[0-9]+\.[0-9]+\.[0-9]+", version
    ):
        raise ValueError(
            ".fvmrc must select an exact stable Flutter version, for example 3.50.4"
        )
    return directory, version


def measure(directory, version, output_directory, *, check_format=False, analyze=False):
    tool = ["flutter", "--no-version-check"]
    installed = subprocess.check_output(
        [*tool, "--version", "--machine"], cwd=directory, text=True
    )
    if json.loads(installed).get("frameworkVersion") != version:
        raise ValueError(
            f"Installed Flutter does not match the .fvmrc version {version}"
        )
    subprocess.run(
        [*tool, "pub", "get", "--enforce-lockfile"], cwd=directory, check=True
    )

    if check_format:
        paths = [
            name
            for name in ("lib", "test", "integration_test")
            if (directory / name).is_dir()
        ]
        if paths:
            subprocess.run(
                ["dart", "format", "--output=none", "--set-exit-if-changed", *paths],
                cwd=directory,
                check=True,
            )

    if analyze:
        subprocess.run([*tool, "analyze", "--no-pub"], cwd=directory, check=True)

    report_directory = Path(
        tempfile.mkdtemp(prefix="flutter-coverage-", dir=output_directory)
    )
    lcov = report_directory / "lcov.info"
    subprocess.run(
        [*tool, "test", "--no-pub", "--branch-coverage", "--coverage-path", str(lcov)],
        cwd=directory,
        check=True,
    )
    markdown = render_summary(lcov.read_text(encoding="utf-8"))
    summary = report_directory / "summary.md"
    summary.write_text(markdown, encoding="utf-8")
    append_step_summary(markdown)
    return {"lcov": lcov, "summary": summary}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "measure"))
    parser.add_argument("--format", choices=("true", "false"), default="false")
    parser.add_argument("--analyze", choices=("true", "false"), default="false")
    args = parser.parse_args()
    try:
        directory, version = read_project(
            Path(os.environ["GITHUB_WORKSPACE"]), Path(os.environ["FLUTTER_PROJECT"])
        )
        if args.mode == "prepare":
            outputs = {"version": version}
        else:
            outputs = measure(
                directory,
                version,
                Path(os.environ["RUNNER_TEMP"]),
                check_format=args.format == "true",
                analyze=args.analyze == "true",
            )
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            for name, value in outputs.items():
                print(f"{name}={value}", file=output)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Flutter coverage: {error}\n")


if __name__ == "__main__":
    main()
