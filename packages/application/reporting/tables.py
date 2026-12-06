"""Build report rows and simple tables without assigning business meaning."""

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .types import ReportCell, ReportRow, ReportTable


def report_rows(values: Iterable[Iterable[object]]) -> tuple[ReportRow, ...]:
    return tuple(
        ReportRow(tuple(value if isinstance(value, ReportCell) else ReportCell(str(value)) for value in row))
        for row in values
    )


def report_table(
    key: str,
    title: str,
    columns: Sequence[str],
    values: Iterable[Iterable[object]],
    footnotes: tuple[str, ...] = (),
    *,
    landscape: bool = False,
) -> ReportTable:
    return ReportTable(key, title, tuple(columns), report_rows(values), landscape=landscape, footnotes=footnotes)


def frozen_component_subtotal(trace: Mapping[str, Any], component: str) -> tuple[object, bool] | None:
    """Return the frozen subtotal and whether the component had any recorded lines."""
    groups = {line["group"] for line in trace["lines"] if line.get("component") == component}
    if len(groups) > 1 or not groups.issubset(trace["subtotals"]):
        return None
    if not groups:
        return "0", False
    return trace["subtotals"][next(iter(groups))], True
