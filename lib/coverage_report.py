"""Publish a Markdown summary from evaluated coverage results."""

import json
import os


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
