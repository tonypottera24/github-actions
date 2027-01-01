"""Measure node:test once, then evaluate the recorded native coverage."""

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from decimal import Decimal
from html import escape
from pathlib import Path

LIB = Path(__file__).resolve().parent
EXTENSIONS = (".mjs", ".js", ".cjs")


def relative(value, *, pattern=False):
    if (
        not isinstance(value, str)
        or not value
        or value.startswith(("-", "/", "!"))
        or ".." in Path(value).parts
        or any(c in value for c in "\\\n\r\0")
        or (not pattern and any(c in value for c in "*?[]{}"))
    ):
        raise ValueError(f"Invalid project path: {value!r}")
    return value


def inside(root, value):
    path = (root / relative(value)).resolve(strict=True)
    if not path.is_relative_to(root):
        raise ValueError("Path outside the project")
    return path


def revision(root):
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=root, text=True
    ).strip()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.write("\n")


def inventory(root, policy):
    if (
        policy["version"] != 1
        or type(policy["minimum_tests"]) is not int
        or policy["minimum_tests"] < 1
    ):
        raise ValueError("Expected policy version 1 and a positive test count")
    if not isinstance(policy["source_roots"], list) or not isinstance(
        policy.get("test_files", []), list
    ):
        raise ValueError("Source roots and test files must be lists")
    sources = set()
    for name in policy["source_roots"]:
        base = inside(root, name)
        if base != root / name:
            raise ValueError("Source roots must not be symlinks")
        for entry in base.rglob("*") if base.is_dir() else [base]:
            if entry.is_symlink():
                raise ValueError("Source symlinks are unsupported")
            if entry.is_file() and entry.suffix in EXTENSIONS:
                sources.add(entry.relative_to(root).as_posix())
    for path, reason in policy["excluded"].items():
        if path not in sources or not isinstance(reason, str) or not reason.strip():
            raise ValueError(f"Stale or unexplained source exclusion: {path}")
        sources.remove(path)
    if not sources:
        raise ValueError("Empty JavaScript source inventory")
    return sources


def output_dir(root):
    output = root / "coverage"
    if output.is_symlink():
        raise ValueError("Coverage output must not be a symlink")
    output.mkdir(exist_ok=True)
    return output


def run(workspace, directory, policy_path):
    root = inside(workspace, directory)
    policy = read(inside(root, policy_path))
    sources = inventory(root, policy)
    runtime = subprocess.check_output(["node", "--version"], text=True).strip()
    if (root / ".nvmrc").exists() and runtime != "v" + inside(
        root, ".nvmrc"
    ).read_text().strip():
        raise ValueError("Use the Node.js version pinned in .nvmrc")
    output = output_dir(root)
    for name in (
        "measurement.json",
        "tests.xml",
        "lcov.info",
        "summary.json",
        "summary.md",
        "index.html",
    ):
        (output / name).unlink(missing_ok=True)
    # A fresh directory keeps partial results and stale profiles out of this run.
    with tempfile.TemporaryDirectory() as directory_name:
        temp = Path(directory_name)
        env = dict(os.environ, NODE_COVERAGE_OUTPUT=str(temp))
        env.pop("NODE_V8_COVERAGE", None)
        command = [
            "node",
            "--test",
            "--experimental-test-coverage",
            "--test-coverage-include-all",
            f"--test-reporter={LIB / 'node_coverage_reporter.mjs'}",
            "--test-reporter-destination=stdout",
            "--test-reporter=junit",
            f"--test-reporter-destination={temp / 'tests.xml'}",
        ]
        for name in policy["source_roots"]:
            if (root / name).is_dir():
                command.extend(
                    f"--test-coverage-include={name}/**/*{ext}" for ext in EXTENSIONS
                )
            else:
                command.append(f"--test-coverage-include={name}")
        command.extend(
            f"--test-coverage-exclude={relative(name)}" for name in policy["excluded"]
        )
        command.extend(
            relative(name, pattern=True) for name in policy.get("test_files", [])
        )
        commit = revision(root)
        result = subprocess.run(command, cwd=root, env=env)
        for name in ("tests.xml", "lcov.info"):
            if (temp / name).is_file():
                with (output / name).open("xb") as dest:
                    dest.write((temp / name).read_bytes())
        if result.returncode:
            return result.returncode
        tests = read(temp / "tests.json")
        native = read(temp / "native.json")
    if not tests["success"] or not (output / "lcov.info").stat().st_size:
        raise ValueError("Incomplete native test results")
    suite = ET.parse(output / "tests.xml")
    if (
        not suite.findall(".//testcase")
        or suite.findall(".//failure")
        or suite.findall(".//error")
    ):
        raise ValueError("Missing or failed JUnit tests")
    for row in native["files"]:
        row["path"] = Path(row["path"]).relative_to(root).as_posix()
    if sorted(row["path"] for row in native["files"]) != sorted(sources):
        raise ValueError("Native coverage differs from the declared source inventory")
    measurement = output / "measurement.json"
    write(
        measurement,
        {
            "version": 1,
            "tool": "node:test",
            "runtime": runtime,
            "revision": commit,
            "tests": tests["counts"]["passed"],
            "seconds": round(tests["duration_ms"] / 1000, 3),
            "policy": policy_path,
            "files": native["files"],
        },
    )
    if destination := os.environ.get("GITHUB_OUTPUT"):
        with open(destination, "a", encoding="utf-8") as stream:
            print(
                f"measurement={measurement.relative_to(workspace).as_posix()}",
                file=stream,
            )
    return 0


def counters(file, metric):
    total, covered = file[f"total{metric}Count"], file[f"covered{metric}Count"]
    details = file[metric.lower() + "s"]
    if (
        type(total) is not int
        or type(covered) is not int
        or not 0 <= covered <= total
        or any(type(row["count"]) is not int or row["count"] < 0 for row in details)
        or len(details) != total
        or sum(row["count"] > 0 for row in details) != covered
    ):
        raise ValueError(f"Inconsistent native {metric} counters for {file['path']}")
    return {"count": total, "covered": covered}


def evaluate(policy, rows, tests):
    gates, errors = [], []
    if type(tests) is not int or tests < policy["minimum_tests"]:
        errors.append(
            f"Expected at least {policy['minimum_tests']} passing tests, got {tests}"
        )
    if not isinstance(policy["gates"], list):
        raise ValueError("Expected a list of coverage gates")
    for gate in policy["gates"] or [{"name": "overall", "patterns": ["**"]}]:
        name = gate["name"]
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+", name) or any(
            g["name"] == name for g in gates
        ):
            raise ValueError(f"Invalid or duplicate gate name: {name}")
        if not isinstance(gate["patterns"], list):
            raise ValueError("Expected file patterns for each gate")
        selected = [
            r
            for r in rows
            if any(
                fnmatch.fnmatchcase(r["path"], relative(pattern, pattern=True))
                for pattern in gate["patterns"]
            )
        ]
        if not selected:
            raise ValueError(f"Gate {name} has no measured files")
        item = {"name": name, "files": len(selected)}
        for metric in ("lines", "functions"):
            count = sum(row[metric]["count"] for row in selected)
            covered = sum(row[metric]["covered"] for row in selected)
            floor = gate[f"min_{metric}"] if policy["gates"] else None
            if policy["gates"] and (
                type(floor) not in (int, float)
                or not 0 <= floor <= 100
                or Decimal(str(floor)).as_tuple().exponent < -2
                or not count
            ):
                raise ValueError(f"Invalid or unmeasurable {metric} floor for {name}")
            percent = covered * 100 / count if count else None
            item[metric] = {
                "count": count,
                "covered": covered,
                "percent": percent,
                "minimum": floor,
            }
            if floor is not None and covered * 100 < Decimal(str(floor)) * count:
                errors.append(f"{name} {metric}: {percent:.2f}% is below {floor}%")
        gates.append(item)
    return gates, errors


def report(workspace, measurement, scope_note):
    sys.path.insert(0, str(LIB))
    from coverage_report import write_summary
    from node_coverage_report import render_summary

    path = inside(workspace, measurement)
    root = path.parent.parent
    if not root.is_relative_to(workspace) or path != root / "coverage/measurement.json":
        raise ValueError("Expected a project coverage measurement")
    data = read(path)
    if data["version"] != 1 or data["revision"] != revision(root):
        raise ValueError("Expected coverage from this revision")
    policy = read(inside(root, data.pop("policy")))
    sources = inventory(root, policy)
    files = data.pop("files")
    if sorted(f["path"] for f in files) != sorted(sources):
        raise ValueError("Coverage must include every declared source exactly once")
    rows = [
        {
            "path": f["path"],
            "lines": counters(f, "Line"),
            "functions": counters(f, "Function"),
        }
        for f in files
    ]
    gates, errors = evaluate(policy, rows, data["tests"])
    summary = {**data, "files": rows, "gates": gates, "errors": errors}
    output = output_dir(root)
    write(output / "summary.json", summary)
    write_summary(
        workspace,
        (output / "summary.json").relative_to(workspace),
        render_summary,
        scope_note=scope_note,
    )
    with (output / "index.html").open("x", encoding="utf-8") as stream:
        stream.write(
            '<!doctype html><meta charset="utf-8"><title>Node coverage</title>'
        )
        stream.write(
            "<table><tr><th>File<th>Lines<th>Functions<th>Uncovered lines</tr>"
        )
        for f, row in zip(files, rows, strict=True):
            missing = ", ".join(
                str(line["line"]) for line in f["lines"] if not line["count"]
            )
            stream.write(f"<tr><td>{escape(f['path'])}")
            for key in ("lines", "functions"):
                stream.write(f"<td>{row[key]['covered']}/{row[key]['count']}")
            stream.write(f"<td>{escape(missing)}</tr>")
        stream.write("</table>")
    print((output / "summary.md").read_text(encoding="utf-8"), end="")
    return int(bool(errors))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    measure = commands.add_parser("run")
    measure.add_argument("--directory", default=".")
    measure.add_argument("--policy", default=".github/node-coverage.json")
    publish = commands.add_parser("report")
    publish.add_argument("--measurement", required=True)
    publish.add_argument("--scope-note", default="")
    args = parser.parse_args()
    workspace = Path.cwd().resolve()
    try:
        if args.operation == "run":
            sys.exit(run(workspace, args.directory, args.policy))
        sys.exit(report(workspace, args.measurement, args.scope_note))
    except (OSError, TypeError, KeyError, ValueError, ET.ParseError) as error:
        sys.exit(str(error))
