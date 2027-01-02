"""Run one locked suite and capture the native LLVM measurement."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def inside(parent, path):
    if path.is_absolute():
        raise ValueError("Expected a checkout-relative Cargo workspace")
    resolved = (parent / path).resolve(strict=True)
    if not resolved.is_relative_to(parent) or not resolved.is_dir():
        raise ValueError("Coverage workspace escapes the checkout")
    return resolved


def run(workspace, arguments, clean):
    if not isinstance(arguments, list) or not all(
        isinstance(argument, str) for argument in arguments
    ):
        raise ValueError("Coverage arguments must be a JSON array of strings")
    if any(
        a.startswith(("--fail-under-", "--fail-uncovered-", "--output-", "--no-run"))
        for a in arguments
    ):
        raise ValueError(
            "Pass test selection only. Configure thresholds on report-rust-coverage."
        )
    output = workspace / "target" / "rust-coverage"
    if output.resolve() != output:
        raise ValueError("Coverage output must stay inside the workspace")
    output.mkdir(parents=True, exist_ok=True)
    measurement = output / "measurement.json"
    measurement.unlink(missing_ok=True)
    # --no-report retains counters. Discard them even when restoring a build cache.
    flags = ["--profraw-only"] if clean == "profiles" else []
    subprocess.run(
        ["cargo", "llvm-cov", "clean", *flags, "--locked"], cwd=workspace, check=True
    )
    subprocess.run(
        ["cargo", "llvm-cov", "--locked", "--no-report", *arguments],
        cwd=workspace,
        check=True,
    )
    with tempfile.NamedTemporaryFile(dir=output) as stream:
        subprocess.run(
            ["cargo", "llvm-cov", "report", "--locked", "--json", "--summary-only"],
            cwd=workspace,
            stdout=stream,
            check=True,
        )
        stream.seek(0)
        if json.load(stream).get("type") != "llvm.coverage.json.export":
            raise ValueError("Expected LLVM coverage JSON")
        stream.seek(0)
        with measurement.open("xb") as dest:
            dest.write(stream.read())
    return measurement


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", required=True, type=Path)
    parser.add_argument("--workspace", default=Path("."), type=Path)
    parser.add_argument("--clean", choices=("profiles", "all"), default="profiles")
    parser.add_argument("--arguments", default="[]", type=json.loads)
    args = parser.parse_args()
    root = args.checkout.resolve(strict=True)
    workspace = inside(root, args.workspace)
    relative = workspace.relative_to(root)
    if any(c in str(relative) for c in "\r\n"):
        raise ValueError("Workspace must fit on one line")
    path = run(workspace, args.arguments, args.clean)
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as stream:
            stream.write(f"measurement={path.relative_to(root).as_posix()}\n")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
    except (OSError, ValueError) as error:
        sys.exit(str(error))
