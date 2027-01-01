"""Collect or report Python coverage in a caller-prepared project."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def relative_path(root, value):
    path = Path(value)
    if not value or path.is_absolute() or ".." in path.parts:
        raise ValueError(f"Expected a relative project path: {value!r}")
    return root / path


def test_arguments(value):
    args = json.loads(value)
    if not isinstance(args, list) or not all(
        isinstance(arg, str) and "\0" not in arg for arg in args
    ):
        raise ValueError("Expected a JSON array of test arguments")
    return args


def measure(command, directory, temp, args):
    arguments = test_arguments(args.arguments)
    options = ["run", "--branch"]
    if args.append_to:
        data = Path(args.append_to).resolve(strict=True)
        if not (
            data.is_file()
            and data.parent.parent == temp
            and data.parent.name.startswith("python-coverage-")
            and data.name == ".coverage"
        ):
            raise ValueError("Expected an earlier run-python-coverage output")
        options.append("--append")
    else:
        data = Path(tempfile.mkdtemp(prefix="python-coverage-", dir=temp)) / ".coverage"
    result = subprocess.run(
        [*command, *options, f"--data-file={data}", "-m", args.module, *arguments],
        cwd=directory,
    )
    if result.returncode:
        return result.returncode
    if not data.is_file() or not data.stat().st_size:
        raise ValueError(
            "Expected one coverage database. Combine parallel data before reporting."
        )
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        print(f"data-file={data}", file=output)
    return 0


def report(command, directory, temp, database):
    data = (directory / database).resolve(strict=True)
    if not data.is_file() or not (
        data.is_relative_to(directory) or data.is_relative_to(temp)
    ):
        raise ValueError(
            "Expected a database in the project or runner temporary directory"
        )
    # coverage report can automatically combine and delete neighboring shard
    # files. Report only the selected database and keep all inputs reusable.
    with tempfile.TemporaryDirectory(dir=temp) as isolated:
        selected = Path(isolated) / ".coverage"
        shutil.copyfile(data, selected)
        result = subprocess.run(
            [*command, "report", f"--data-file={selected}", "--format=markdown"],
            cwd=directory,
            stdout=subprocess.PIPE,
            encoding="utf-8",
        )
    sys.stdout.write(result.stdout)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
        summary.write(result.stdout)
    return result.returncode


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    run = commands.add_parser("run")
    run.add_argument("--module", choices=("unittest", "pytest"), required=True)
    run.add_argument("--arguments", required=True)
    run.add_argument("--append-to", default="")
    publish = commands.add_parser("report")
    publish.add_argument("--data-file", required=True)
    for command in (run, publish):
        command.add_argument("--directory", required=True)
        command.add_argument("--python", required=True)
    args = parser.parse_args(argv)

    checkout = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
    temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    directory = relative_path(checkout, args.directory).resolve(strict=True)
    if not directory.is_dir() or not directory.is_relative_to(checkout):
        raise ValueError("Expected a project directory inside the checkout")
    # Resolving the interpreter symlink would bypass the virtual environment.
    python = relative_path(checkout, args.python)
    if not python.parent.resolve(strict=True).is_relative_to(checkout):
        raise ValueError("Expected the interpreter inside the checkout")
    command = [str(python), "-B", "-m", "coverage"]
    if args.operation == "run":
        return measure(command, directory, temp, args)
    return report(command, directory, temp, args.data_file)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(str(error))
