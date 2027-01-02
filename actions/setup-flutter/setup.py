"""Select and verify a locked project's Flutter SDK."""

import argparse
import json
import os
import re
import subprocess
from pathlib import Path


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


def verify(directory, version):
    tool = ["flutter", "--no-version-check"]
    installed = subprocess.check_output(
        [*tool, "--version", "--machine"], cwd=directory, text=True
    )
    if json.loads(installed).get("frameworkVersion") != version:
        raise ValueError(
            f"Installed Flutter does not match the .fvmrc version {version}"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("prepare", "verify"))
    parser.add_argument("--directory", type=Path, default=Path("."))
    parser.add_argument("--cache-mode", choices=("read-write", "restore-only"))
    args = parser.parse_args()
    try:
        directory, version = read_project(
            Path(os.environ["GITHUB_WORKSPACE"]), args.directory
        )
        if args.operation == "verify":
            verify(directory, version)
        else:
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                print(f"version={version}", file=output)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Flutter setup failed: {error}\n")
