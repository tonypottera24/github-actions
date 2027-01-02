"""Check an existing project with its prepared tools."""

import argparse
import json
import os
import subprocess
import tempfile
import time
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


def flutter_commands(directory, args):
    if not contained_path(directory, "pubspec.yaml").is_file():
        raise ValueError("Select a Flutter project containing pubspec.yaml")
    paths = []
    for name in ("lib", "test", "integration_test"):
        if (directory / name).is_dir():
            contained_path(directory, name)
            paths.append(name)
    commands = []
    if paths:
        commands.append(
            ["dart", "format", "--output=none", "--set-exit-if-changed", *paths]
        )
    commands.append(["flutter", "--no-version-check", "analyze", "--no-pub"])
    return commands


def go_commands(directory, args):
    if not contained_path(directory, "go.mod").is_file():
        raise ValueError("Select a module directory containing go.mod")

    def fail(error):
        raise error

    # gofmt walks into other modules and vendored dependencies. Select files
    # independently of the runner's build tags so other platforms stay checked.
    unformatted = []
    for root, dirs, files in os.walk(directory, onerror=fail):
        base = Path(root)
        dirs[:] = [
            name
            for name in dirs
            if name != "vendor" and not (base / name / "go.mod").is_file()
        ]
        sources = [
            f"./{(base / name).relative_to(directory)}"
            for name in files
            if name.endswith(".go")
            and not name.startswith(".")
            and not (base / name).is_symlink()
        ]
        if sources:
            listed = subprocess.check_output(
                ["gofmt", "-l", *sources], cwd=directory, text=True
            )
            unformatted.extend(listed.splitlines())
    if unformatted:
        raise ValueError("Run gofmt on these files:\n" + "\n".join(sorted(unformatted)))
    return [["go", "mod", "tidy", "-diff"], ["go", "vet", "./..."]]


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


def terraform_quality(directory, args):
    if not args.roots or not set(args.skip_tests).issubset(args.roots):
        raise ValueError(
            "Select at least one root and skip tests only for selected roots"
        )
    timeout = int(args.root_timeout_seconds) if args.root_timeout_seconds else None
    if timeout is not None and timeout <= 0:
        raise ValueError("The root timeout must be positive")

    # Validate every input before starting any provider or test process.
    selected = set()
    for root in args.roots:
        path = contained_path(directory, root)
        if path in selected or not path.is_dir():
            raise ValueError(f"Expected a distinct Terraform root: {root!r}")
        if not any(
            p.is_file() and p.name.endswith((".tf", ".tf.json")) for p in path.iterdir()
        ):
            raise ValueError(f"No Terraform configuration in {root!r}")
        selected.add(path)

    results = []

    def run(label, phase, arguments, env, started):
        print(f"::group::{label} / {phase}", flush=True)
        now = time.monotonic()
        remaining = None if timeout is None else max(0, timeout - (now - started))
        try:
            subprocess.run(
                ["terraform", *arguments],
                cwd=directory,
                env=env,
                timeout=remaining,
                check=True,
            )
            code = 0
        except subprocess.CalledProcessError as error:
            code = error.returncode
        except subprocess.TimeoutExpired:
            print(f"Exceeded the {timeout}-second Terraform deadline")
            code = 124
        except OSError as error:
            print(f"Cannot execute Terraform: {error}")
            code = 1
        elapsed = time.monotonic() - now
        results.append((label, phase, code, elapsed))
        print(
            f"{label} / {phase}: exit {code}, {elapsed:.3f}s\n::endgroup::", flush=True
        )
        return code == 0

    env = {**os.environ, "TF_IN_AUTOMATION": "true", "TF_INPUT": "false"}
    validate = args.mode == "validate"
    if validate:
        run("repository", "fmt", ["fmt", "-check", "-recursive"], env, time.monotonic())

    # Keep the caller's provider cache, but never share initialized backend data
    # between roots, even when one directory contains another.
    with tempfile.TemporaryDirectory(prefix="terraform-quality-") as data:
        for index, root in enumerate(args.roots):
            root_env = {**env, "TF_DATA_DIR": str(Path(data) / str(index))}
            started = time.monotonic()
            chdir = f"-chdir={root}"
            if not run(
                root,
                "init",
                [chdir, "init", "-backend=false", "-lockfile=readonly"],
                root_env,
                started,
            ):
                continue
            if validate and run(
                root, "validate", [chdir, "validate"], root_env, started
            ):
                if root not in args.skip_tests:
                    run(root, "test", [chdir, "test"], root_env, started)

    title = "validation" if validate else "cache preparation"
    report = f"\n### Terraform {title}\n\n"
    report += "| Root | Phase | Exit code | Seconds |\n| --- | --- | --- | --- |\n"
    for root, phase, code, elapsed in results:
        report += f"| {root} | {phase} | {code} | {elapsed:.3f} |\n"
    print(report)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a") as output:
            output.write(report)
    return next((code for _, _, code, _ in results if code), 0)


def main():
    parent = argparse.ArgumentParser(add_help=False)
    parent.add_argument("--checkout", type=Path, required=True)
    parent.add_argument("--directory", default=".")
    parser = argparse.ArgumentParser(description=__doc__)
    languages = parser.add_subparsers(dest="language", required=True)

    flutter = languages.add_parser("flutter", parents=[parent])
    flutter.set_defaults(commands=flutter_commands)

    go = languages.add_parser("go", parents=[parent])
    go.set_defaults(commands=go_commands)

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

    terraform = languages.add_parser("terraform", parents=[parent])
    terraform.add_argument("--roots", type=string_array, default='["."]')
    terraform.add_argument("--skip-tests", type=string_array, default="[]")
    terraform.add_argument("--root-timeout-seconds", default="")
    terraform.add_argument(
        "--mode", choices=("validate", "warm-cache"), default="validate"
    )

    args = parser.parse_args()
    try:
        directory = contained_path(args.checkout.resolve(strict=True), args.directory)
        if not directory.is_dir():
            raise ValueError("Select a project directory")
        if args.language == "terraform":
            raise SystemExit(terraform_quality(directory, args))
        for command in args.commands(directory, args):
            subprocess.run(command, cwd=directory, check=True)
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Quality check failed: {error}\n")


if __name__ == "__main__":
    main()
