"""Render the Markdown summary of an evaluated Node coverage report."""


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
