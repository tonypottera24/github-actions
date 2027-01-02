"""Measure a Go module's tests or evaluate an existing statement profile."""

import argparse
import os
import re
import subprocess
import tempfile
from pathlib import Path


def module_directory(directory):
    root = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
    module = (root / directory).resolve(strict=True)
    if (
        not directory
        or Path(directory).is_absolute()
        or not module.is_relative_to(root)
    ):
        raise ValueError("Expected a module directory relative to the checkout")
    manifest = module / "go.mod"
    if not manifest.is_file() or not manifest.resolve().is_relative_to(module):
        raise ValueError("Select a module directory containing go.mod")
    return module


def measure(module, temp, race):
    profile = Path(tempfile.mkdtemp(prefix="go-coverage-", dir=temp)) / "coverage.out"
    # Disable test-result reuse so the profile and status describe this run.
    command = ["go", "test", "-count=1", "-v", f"-coverprofile={profile}"]
    if race:
        command.append("-race")
    subprocess.run([*command, "./..."], cwd=module, check=True)
    if not profile.is_file() or not profile.stat().st_size:
        raise ValueError("Go tests did not produce a coverage profile")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"profile={profile}", file=output)


def report(module, temp, profile, minimum):
    if minimum and (
        not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9])?", minimum) or float(minimum) > 100
    ):
        raise ValueError(
            "Expected a minimum percentage from 0 to 100 to one decimal place"
        )
    base = temp if Path(profile).is_absolute() else module
    profile = (base / profile).resolve(strict=True)
    if not profile.is_file() or not profile.is_relative_to(base):
        raise ValueError("Expected a runner temp profile or a module-relative file")
    text = subprocess.check_output(
        ["go", "tool", "cover", f"-func={profile}"], cwd=module, text=True
    )
    print(text, end="")
    lines = text.splitlines()
    if len(lines) < 2:
        raise ValueError("No Go functions were measured")
    total = re.fullmatch(r"total:\s+\(statements\)\s+(\d+\.\d)%", lines[-1])
    if not total:
        raise ValueError("Missing Go statement coverage total")
    percent = total[1]
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"coverage={percent}", file=output)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
        print(
            f"### Go statement coverage\n\n**{percent}%** of statements covered.",
            file=summary,
        )
        if minimum:
            print(f"Minimum required: {minimum}%.", file=summary)
    if minimum and float(percent) < float(minimum):
        raise ValueError(f"Go coverage {percent}% is below {minimum}%")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    run = commands.add_parser("run")
    run.add_argument("--directory", default=".")
    run.add_argument("--race", choices=["true", "false"], default="false")
    render = commands.add_parser("report")
    render.add_argument("--directory", default=".")
    render.add_argument("--profile", required=True)
    render.add_argument("--minimum", default="")
    args = parser.parse_args()
    try:
        module = module_directory(args.directory)
        temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
        if args.operation == "run":
            measure(module, temp, args.race == "true")
        else:
            report(module, temp, args.profile, args.minimum)
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)
    except (ValueError, OSError) as error:
        parser.exit(1, f"Go coverage failed: {error}\n")
