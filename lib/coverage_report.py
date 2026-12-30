"""Publish a Markdown summary from evaluated coverage results."""

import argparse
import json
import os
import sys
from pathlib import Path


def append_step_summary(markdown):
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as output:
            output.write(markdown)


def write_summary(workspace, report_file, render_summary, *, scope_note=""):
    workspace = workspace.resolve(strict=True)
    if report_file.is_absolute() or report_file.suffix != ".json":
        raise ValueError("The report must be a checkout-relative JSON path")
    report = (workspace / report_file).resolve(strict=True)
    if not report.is_relative_to(workspace) or not report.is_file():
        raise ValueError("The report must be a file inside the checkout")

    markdown = render_summary(
        json.loads(report.read_text(encoding="utf-8")), scope_note=scope_note
    )
    with report.with_suffix(".md").open("x", encoding="utf-8") as output:
        output.write(markdown)
    append_step_summary(markdown)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", required=True, choices=("node", "rust"))
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--scope-note", default="")
    args = parser.parse_args()

    # Isolated mode omits the action's own source directory from the import path.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    if args.format == "rust":
        from lib.rust_coverage_summary import render_summary
    else:
        from lib.node_coverage_report import render_summary
    write_summary(
        args.workspace, args.report, render_summary, scope_note=args.scope_note
    )


if __name__ == "__main__":
    main()
