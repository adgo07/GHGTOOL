"""Build report rows and simple tables without assigning business meaning."""

from collections.abc import Iterable, Sequence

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
