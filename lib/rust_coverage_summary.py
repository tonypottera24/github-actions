"""Evaluate Rust coverage counters and publish reports without executing tests."""

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

if __name__ == "__main__":
    # Isolated mode omits the directory containing the action helpers.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from coverage_report import append_step_summary
else:
    from .coverage_report import append_step_summary

METRICS = ("lines", "functions")


def minimum(value):
    if type(value) not in (int, float, Decimal):
        raise ValueError("coverage minimum must be a number")
    number = Decimal(str(value))
    if (
        not number.is_finite()
        or not 0 <= number <= 100
        or number * 100 != (number * 100).to_integral_value()
    ):
        raise ValueError("coverage minimum requires 0..100 and at most two decimals")
    return number


def counters(raw, metric):
    count, covered = raw[metric]["count"], raw[metric]["covered"]
    if type(count) is not int or type(covered) is not int or not 0 <= covered <= count:
        raise ValueError("invalid coverage counters")
    return {"count": count, "covered": covered}


def evaluate(gates, reports):
    results, errors = [], []
    names = set()
    for gate in gates:
        name, stage, patterns = gate["name"], gate["stage"], gate["patterns"]
        if not re.fullmatch(r"[a-z][a-z0-9-]*", name) or name in names:
            raise ValueError("invalid or duplicate coverage gate name")
        names.add(name)
        if (
            not isinstance(patterns, list)
            or not patterns
            or not all(isinstance(p, str) and p for p in patterns)
        ):
            raise ValueError("invalid coverage gate patterns")
        selected = [
            row
            for row in reports[stage]
            if any(fnmatch.fnmatchcase(row["path"], p) for p in patterns)
        ]
        if not selected:
            raise ValueError(f"coverage gate {name} has no source files")
        row = {"name": name, "stage": stage, "files": len(selected)}
        for metric in METRICS:
            counts = [counters(file, metric) for file in selected]
            count = sum(c["count"] for c in counts)
            covered = sum(c["covered"] for c in counts)
            floor = minimum(gate[f"min_{metric}"]) if f"min_{metric}" in gate else None
            if not count and (floor is not None or metric == "lines"):
                raise ValueError(f"coverage gate {name} has no {metric}")
            percent = Decimal(covered) * 100 / count if count else None
            row[metric] = {
                "count": count,
                "covered": covered,
                "percent": float(percent) if count else None,
                "minimum": float(floor) if floor is not None else None,
            }
            if floor is not None and covered * 100 < floor * count:
                errors.append(f"{name} {metric}: {percent:.2f}% is below {floor}%")
        results.append(row)
    if not results or {g["stage"] for g in results} != set(reports):
        raise ValueError("every measured stage requires a gate")
    return results, errors


def llvm_rows(data, source):
    # Use LLVM's own totals for the ordinary Cargo suite. A merged native
    # profile can carry absolute paths from another checkout.
    [unit] = data["data"]
    summary = unit["totals"]
    if source:
        if (
            Path(source).is_absolute()
            or ".." in Path(source).parts
            or source != Path(source).as_posix()
        ):
            raise ValueError("expected a relative source path")
        matches = [
            f
            for f in unit["files"]
            if f["filename"] == source or f["filename"].endswith("/" + source)
        ]
        if len(matches) != 1:
            raise ValueError(
                f"expected exactly one measured file for {source}, found {len(matches)}"
            )
        summary = matches[0]["summary"]
    return {
        "tests": [
            {"path": source or "overall", **{m: counters(summary, m) for m in METRICS}}
        ]
    }


def render_summary(report, *, scope_note=""):
    def pct(n):
        return "—" if n is None else f"{n:.2f}%"

    lines = [
        "## Rust coverage",
        "",
        f"Scope: {report['suite']}. Source revision: {report['revision']}.",
        "",
        "| Gate | Report | Lines | Minimum | Functions | Minimum |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for gate in report["gates"]:
        line, func = gate["lines"], gate["functions"]
        lines.append(
            f"| {gate['name']} | {gate['stage']} | {pct(line['percent'])} | "
            f"{pct(line['minimum'])} | {pct(func['percent'])} | {pct(func['minimum'])} |"
        )
    if scope_note:
        lines.extend(("", scope_note))
    if "seconds" in report:
        lines.extend(("", f"Elapsed: {report['seconds']} seconds."))
    lines.extend(f"- FAILED: {error}" for error in report["errors"])
    return "\n".join(lines) + "\n"


def publish(root, data, policy, revision, *, source="", floors=None, scope_note=""):
    if data.get("type") == "llvm.coverage.json.export":
        if policy is not None:
            raise ValueError("use source and minimum inputs for LLVM JSON")
        reports = llvm_rows(data, source)
        gates = [
            {
                "name": "overall" if not source else "source",
                "stage": "tests",
                "patterns": ["**"],
                **(floors or {}),
            }
        ]
        summary = {
            "version": 1,
            "revision": revision,
            "suite": source or "cargo-llvm-cov",
        }
    else:
        if (
            source
            or floors
            or not policy
            or policy["version"] != 1
            or data["version"] != 1
        ):
            raise ValueError("staged measurements require a version 1 coverage policy")
        if data["revision"] != revision or data["suite"] != policy["suite"]:
            raise ValueError("coverage revision or suite mismatch")
        reports = data["files"]
        gates = policy["gates"]
        for rows in reports.values():
            if len({f["path"] for f in rows}) != len(rows):
                raise ValueError("duplicate measured source")
        summary = dict(data)
    summary["gates"], summary["errors"] = evaluate(gates, reports)
    output = root / "coverage"
    if output.is_symlink():
        raise ValueError("coverage output must not be a symlink")
    output.mkdir(exist_ok=True)
    markdown = render_summary(summary, scope_note=scope_note)
    for name, content in (
        ("summary.json", json.dumps(summary, indent=2, allow_nan=False) + "\n"),
        ("summary.md", markdown),
    ):
        target = output / name
        target.unlink(missing_ok=True)
        with target.open("x", encoding="utf-8") as f:
            f.write(content)
    append_step_summary(markdown)
    print(markdown, end="", flush=True)
    return int(bool(summary["errors"]))


def read_input(root, filename):
    path = (root / filename).resolve(strict=True)
    if not path.is_relative_to(root) or path.suffix != ".json" or not path.is_file():
        raise ValueError("coverage input must be a JSON file inside the checkout")
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measurement", required=True)
    parser.add_argument("--policy", default="")
    parser.add_argument("--source", default="")
    parser.add_argument("--min-lines", default="")
    parser.add_argument("--min-functions", default="")
    parser.add_argument("--scope-note", default="")
    args = parser.parse_args()
    root = Path.cwd().resolve()
    data = read_input(root, args.measurement)
    policy = read_input(root, args.policy) if args.policy else None
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    floors = {
        name: Decimal(value)
        for name, value in (
            ("min_lines", args.min_lines),
            ("min_functions", args.min_functions),
        )
        if value
    }
    return publish(
        root,
        data,
        policy,
        revision,
        source=args.source,
        floors=floors,
        scope_note=args.scope_note,
    )


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        KeyError,
        TypeError,
        ValueError,
        InvalidOperation,
        OSError,
        subprocess.CalledProcessError,
    ) as error:
        sys.exit(f"Invalid Rust coverage: {error}")
