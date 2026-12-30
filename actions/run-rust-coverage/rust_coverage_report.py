"""Export cargo-llvm-cov results and publish a CI summary."""

import os


def report_command(*arguments):
    return ["cargo", "llvm-cov", "report", *arguments, "--locked"]


def export_reports(command, output, name):
    for format in ("json", "lcov"):
        command(
            report_command(
                f"--{format}", "--output-path", str(output / f"{name}.{format}")
            )
        )
    command(report_command("--html", "--output-dir", str(output / name)))


def publish_summary(markdown):
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as file:
            file.write(markdown)
    print(markdown, end="", flush=True)
