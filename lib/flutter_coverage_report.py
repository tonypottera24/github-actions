"""Summarize line and branch hits reported by Flutter's LCOV formatter."""


def render_summary(report):
    totals = {"lines": [0, 0], "branches": [0, 0]}
    sources = set()
    source_open = False
    for row in report.splitlines():
        field, _, value = row.partition(":")
        if field == "SF":
            if source_open or not value or value in sources:
                raise ValueError("Expected one complete LCOV record per source file")
            sources.add(value)
            source_open = True
        elif field == "end_of_record":
            source_open = False
        elif field in ("DA", "BRDA"):
            if not source_open:
                raise ValueError("Found LCOV coverage data outside a source record")
            columns = value.split(",")
            metric, index = ("lines", 1) if field == "DA" else ("branches", 3)
            if len(columns) <= index:
                raise ValueError(f"Incomplete {field} coverage record")
            count = columns[index]
            hits = 0 if field == "BRDA" and count == "-" else int(count)
            if hits < 0:
                raise ValueError(f"Negative hit count in {field} coverage record")
            totals[metric][0] += hits > 0
            totals[metric][1] += 1

    if source_open or not totals["lines"][1]:
        raise ValueError(
            "Flutter did not produce a complete LCOV report with measured lines"
        )

    markdown = [
        "## Flutter test coverage",
        "",
        "| Metric | Covered | Measured | Coverage |",
        "| --- | ---: | ---: | ---: |",
    ]
    for metric, (covered, measured) in totals.items():
        if measured:
            markdown.append(
                f"| {metric.title()} | {covered} | {measured} | {covered / measured:.2%} |"
            )
    markdown.extend(("", "Scope includes the Dart sources listed in the LCOV report."))
    return "\n".join(markdown) + "\n"
