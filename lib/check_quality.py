"""Check an existing Python or Rust project with its prepared tools."""

import argparse
import json
import subprocess
from pathlib import Path


def contained_path(root, name):
    path = Path(name)
    if not name or path.is_absolute():
        raise ValueError(f"Expected a relative path inside {root}: {name!r}")
    resolved = (root / path).resolve(strict=True)
    if not resolved.is_relative_to(root):
        raise ValueError(f"Path escapes {root}: {name!r}")
    return resolved


def string_array(value):
    try:
        items = json.loads(value)
    except json.JSONDecodeError as error:
        raise argparse.ArgumentTypeError("Expected a JSON array of strings") from error
    if not isinstance(items, list) or not all(
        isinstance(item, str) and item and not any(c in item for c in "\0\r\n")
        for item in items
    ):
        raise argparse.ArgumentTypeError("Expected a JSON array of nonempty strings")
    return items


def python_commands(directory, args):
    if not args.targets:
        raise ValueError("Select at least one Ruff target")
    for target in args.targets:
        contained_path(directory, target)

    ruff = args.ruff_executable
    if ruff != "ruff":
        executable = contained_path(directory, ruff)
        if not executable.is_file():
            raise ValueError(f"Expected an installed Ruff executable: {ruff!r}")
        ruff = str(executable)

    # Honor the project's exclusions even if the caller names a file directly.
    targets = ["--force-exclude", "--", *args.targets]
    return [[ruff, "format", "--check", *targets], [ruff, "check", *targets]]


def clippy_selection(value):
    arguments = string_array(value)
    parser = argparse.ArgumentParser(
        prog="clippy-arguments", add_help=False, allow_abbrev=False
    )
    for option in (
        "--workspace",
        "--all-targets",
        "--all-features",
        "--no-default-features",
        "--lib",
        "--bins",
        "--tests",
        "--benches",
        "--examples",
    ):
        parser.add_argument(option, action="store_true")
    parser.add_argument("-p", "--package", action="append")
    for option in (
        "--target",
        "--features",
        "--exclude",
        "--bin",
        "--test",
        "--bench",
        "--example",
    ):
        parser.add_argument(option, action="append")
    parser.parse_args(arguments)
    return arguments


def rust_commands(directory, args):
    if not contained_path(directory, "Cargo.toml").is_file():
        raise ValueError("Select a project directory containing Cargo.toml")
    commands = []
    if args.checks in ("both", "format"):
        scope = ["--all"] if args.format_all == "true" else []
        commands.append(["cargo", "fmt", *scope, "--", "--check"])
    if args.checks in ("both", "lint"):
        commands.append(
            [
                "cargo",
                "clippy",
                "--locked",
                *args.clippy_arguments,
                "--",
                "-D",
                "warnings",
            ]
        )
    return commands


def main():
    parent = argparse.ArgumentParser(add_help=False)
    parent.add_argument("--checkout", type=Path, required=True)
    parent.add_argument("--directory", default=".")
    parser = argparse.ArgumentParser(description=__doc__)
    languages = parser.add_subparsers(required=True)

    python = languages.add_parser("python", parents=[parent])
    python.add_argument("--ruff-executable", default="ruff")
    python.add_argument("--targets", type=string_array, default='["."]')
    python.set_defaults(commands=python_commands)

    rust = languages.add_parser("rust", parents=[parent])
    rust.add_argument("--checks", choices=("both", "format", "lint"), default="both")
    rust.add_argument("--format-all", choices=("true", "false"), default="true")
    rust.add_argument(
        "--clippy-arguments",
        type=clippy_selection,
        default='["--workspace", "--all-targets"]',
    )
    rust.set_defaults(commands=rust_commands)

    args = parser.parse_args()
    try:
        directory = contained_path(args.checkout.resolve(strict=True), args.directory)
        if not directory.is_dir():
            raise ValueError("Select a project directory")
        for command in args.commands(directory, args):
            subprocess.run(command, cwd=directory, check=True)
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Quality check failed: {error}\n")


if __name__ == "__main__":
    main()
