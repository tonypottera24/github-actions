"""Run a Go module's tests and evaluate the total reported by go tool cover."""

import argparse
import os
import re
import subprocess
import tempfile
from pathlib import Path


def measure(directory, race, minimum):
    root = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
    module = (root / directory).resolve(strict=True)
    if (
        not directory
        or Path(directory).is_absolute()
        or not module.is_relative_to(root)
    ):
        raise ValueError("Expected a module directory relative to the checkout")
    if not (module / "go.mod").is_file():
        raise ValueError("Select a module directory containing go.mod")
    if minimum and (
        not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9])?", minimum) or float(minimum) > 100
    ):
        raise ValueError(
            "Expected a minimum percentage from 0 to 100 to one decimal place"
        )

    temp = tempfile.mkdtemp(prefix="go-coverage-", dir=os.environ["RUNNER_TEMP"])
    profile = Path(temp) / "coverage.out"
    # Disable test-result reuse so the profile and status describe this run.
    command = ["go", "test", "-count=1", "-v", f"-coverprofile={profile}"]
    if race:
        command.append("-race")
    subprocess.run([*command, "./..."], cwd=module, check=True)
    report = subprocess.check_output(
        ["go", "tool", "cover", f"-func={profile}"], cwd=module, text=True
    )
    print(report, end="")
    lines = report.splitlines()
    if len(lines) < 2:
        raise ValueError("No Go functions were measured")
    total = re.fullmatch(r"total:\s+\(statements\)\s+(\d+\.\d)%", lines[-1])
    if not total:
        raise ValueError("Missing Go statement coverage total")
    percent = total[1]
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print(f"profile={profile}\ncoverage={percent}", file=output)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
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
    parser.add_argument("--directory", default=".")
    parser.add_argument("--race", choices=["true", "false"], default="false")
    parser.add_argument("--minimum", default="")
    args = parser.parse_args()
    try:
        measure(args.directory, args.race == "true", args.minimum)
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)
    except (ValueError, OSError) as error:
        parser.exit(1, f"Go coverage failed: {error}\n")
