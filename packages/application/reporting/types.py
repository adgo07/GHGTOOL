"""Presentation-independent business report data shared by all renderers."""
from dataclasses import dataclass, field

REPORT_SCHEMA_VERSION = "3.1.0"


@dataclass(frozen=True, slots=True)
class ReportCell:
    value: str = ""
    unit: str | None = None
    source: str | None = None
    source_detail: str | None = None


@dataclass(frozen=True, slots=True)
class ReportRow:
    cells: tuple[ReportCell, ...]
    note: str | None = None


@dataclass(frozen=True, slots=True)
class ReportTable:
    table_id: str
    title: str
    columns: tuple[str, ...]
    rows: tuple[ReportRow, ...]
    landscape: bool = False
    header_rows: tuple[ReportRow, ...] = ()
    header_merges: tuple[tuple[int, int, int, int], ...] = ()
    body_merges: tuple[tuple[int, int, int, int], ...] = ()
    footnotes: tuple[str, ...] = ()
    column_weights: tuple[float, ...] = ()
    context_label: str | None = None


@dataclass(frozen=True, slots=True)
class ReportSection:
    section_id: str
    title: str
    tables: tuple[ReportTable, ...]
    notes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ReportModel:
    schema_version: str
    record_id: str
    standard_name: str
    standard_version: str
    period_text: str
    prepared_on: str
    basic_information: tuple[tuple[str, str], ...]
    sections: tuple[ReportSection, ...]
    notices: tuple[str, ...]
    supplementary_note: str | None = None
    layout_id: str = ""
    template_sha256: str = ""
    input_template_sha256: str = ""
    input_template_version: str = ""
    # Legacy report model fingerprints predate pagination metadata.
    compact_pagination: bool = field(default=False, repr=False)
    cover_fields: tuple[tuple[str, str], ...] = field(default=(), repr=False)




def signature_section(signatory: str = "法定代表人或授权代表") -> ReportSection:
    return ReportSection("signature", "报告签署（由报告主体确认）", (), (
        "本企业承诺对本报告的真实性负责。",
        f"{signatory}签字 ________________",
        "日期 ______ 年 ____ 月 ____ 日",
    ))
