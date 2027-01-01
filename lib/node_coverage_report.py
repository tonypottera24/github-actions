"""Render the Markdown summary of an evaluated Node coverage report."""


def percentage(number):
    return "—" if number is None else f"{number:.2f}%"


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
            f"| {gate['name']} | {percentage(line_coverage['percent'])} | "
            f"{percentage(line_coverage['minimum'])} | {percentage(function_coverage['percent'])} | "
            f"{percentage(function_coverage['minimum'])} |"
        )
    if scope_note:
        lines.extend(("", scope_note))
    lines.extend(("", f"Elapsed: {report['seconds']} seconds."))
    lines.extend(f"- FAILED: {error}" for error in report["errors"])
    return "\n".join(lines) + "\n"
