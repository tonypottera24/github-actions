"""Render the Markdown summary of an evaluated Node coverage report."""

import argparse
import json
import os
from pathlib import Path


def render_summary(report, *, scope_note=""):
    """Format measured results and caller-evaluated coverage gates."""
    lines = [
        "## Node code coverage",
        "",
        f"{report['tool']}; {report['runtime']}; {report['tests']} executed tests; "
        f"revision `{report['revision']}`.",
        "",
        "| Scope | Lines | Minimum | Functions | Minimum |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for gate in report["gates"]:
        line_coverage, function_coverage = gate["lines"], gate["functions"]
        lines.append(
            f"| {gate['name']} | {line_coverage['percent']:.2f}% | "
            f"{line_coverage['minimum']:.2f}% | {function_coverage['percent']:.2f}% | "
            f"{function_coverage['minimum']:.2f}% |"
        )
    if scope_note:
        lines.extend(("", scope_note))
    lines.extend(("", f"Elapsed: {report['seconds']} seconds."))
    lines.extend(f"- FAILED: {error}" for error in report["errors"])
    return "\n".join(lines) + "\n"


def write_summary(workspace, report_file, *, scope_note=""):
    workspace = workspace.resolve(strict=True)
    if report_file.is_absolute() or report_file.suffix != ".json":
        raise ValueError("The report must be a checkout-relative JSON path")
    report = (workspace / report_file).resolve(strict=True)
    if not report.is_relative_to(workspace) or not report.is_file():
        raise ValueError("The report must be a file inside the checkout")

    markdown = render_summary(json.loads(report.read_text(encoding="utf-8")), scope_note=scope_note)
    with report.with_suffix(".md").open("x", encoding="utf-8") as output:
        output.write(markdown)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as output:
            output.write(markdown)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--scope-note", default="")
    args = parser.parse_args()
    write_summary(args.workspace, args.report, scope_note=args.scope_note)


if __name__ == "__main__":
    main()
