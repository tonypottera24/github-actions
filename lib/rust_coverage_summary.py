"""Render the Markdown summary of an evaluated Rust coverage report."""


def render_summary(report, *, scope_note=""):
    """Format the caller's measurements and evaluated gates by report stage."""
    lines = [
        "## Rust coverage",
        "",
        f"Scope: `{report['suite']}`. Source revision: `{report['revision']}`.",
        "",
        "| Gate | Report | Lines | Minimum | Functions | Minimum |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for gate in report["gates"]:
        line_coverage, function_coverage = gate["lines"], gate["functions"]
        lines.append(
            f"| {gate['name']} | {gate['stage']} | {line_coverage['percent']:.2f}% | "
            f"{line_coverage['minimum']:.2f}% | {function_coverage['percent']:.2f}% | "
            f"{function_coverage['minimum']:.2f}% |"
        )
    if scope_note:
        lines.extend(("", scope_note))
    lines.extend(("", f"Elapsed: {report['seconds']} seconds."))
    lines.extend(f"- FAILED: {error}" for error in report["errors"])
    return "\n".join(lines) + "\n"
