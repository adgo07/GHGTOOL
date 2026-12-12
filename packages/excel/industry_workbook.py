"""Input-only Excel adapter for industry subcalculations. Preview never writes a Record."""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException

from packages.excel.ingress import load_input_workbook, populated_rows, read_worksheet_numeric_lexemes
from packages.infrastructure.export_files import publish_export_file
from packages.standards.industry_formula import Formula

FORMAT = "ghgtool.industry.input.v1"
META = "_template"


@dataclass(frozen=True)
class PreviewRow:
    method: str
    label: str
    amount: Decimal
    unit: str


def _headers(formula: Formula) -> tuple[str, ...]:
    return ("明细名称（选填）", *(f"{f.label}（{f.unit}）" for f in formula.fields))


def write_industry_template(
    path: Path, standard_id: str, name: str, formulas: tuple[Formula, ...], *, overwrite: bool = True
) -> None:
    if not formulas:
        raise ValueError("此标准尚无分项模板。")
    book = Workbook()
    book.remove(book.active)
    mapping = []
    for i, formula in enumerate(formulas, 1):
        title = f"{i} {re.sub(r'[\\/*?:\[\]]', ' ', formula.title)}"[:31]
        sheet = book.create_sheet(title)
        mapping.append((title, formula.key))
        sheet.append([formula.title])
        sheet.append([name, formula.clause])
        sheet.append(["每行一笔明细，按表头单位填数。无活动可留空整行；实际零值填 0。"])
        sheet.append(_headers(formula))
        for cell in sheet[4]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="225B71")
            sheet.column_dimensions[cell.column_letter].width = min(64, max(22, len(cell.value) * 2 + 3))
        sheet.freeze_panes = "B5"
    meta = book.create_sheet(META)
    meta.append([FORMAT, standard_id])
    for entry in mapping:
        meta.append(entry)
    meta.sheet_state = "hidden"
    try:
        save_workbook(book, path, overwrite=overwrite)
    finally:
        book.close()


def save_workbook(book: Workbook, path: Path, *, overwrite: bool = True) -> None:
    temp = None
    try:
        with NamedTemporaryFile(dir=Path(path).parent, suffix=".xlsx", delete=False) as handle:
            temp = Path(handle.name)
        book.save(temp)
        publish_export_file(temp, path, overwrite=overwrite)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def read_industry_workbook(path: Path, standard_id: str, formulas: tuple[Formula, ...]) -> tuple[PreviewRow, ...]:
    try:
        source = Path(path).read_bytes()
        lexemes = read_worksheet_numeric_lexemes(source)
        book = load_input_workbook(source)
    except (BadZipFile, InvalidFileException, KeyError) as exc:
        raise ValueError("无法读取分项输入工作簿，请核对文件格式。") from exc
    try:
        if META not in book:
            raise ValueError("工作簿缺少标准及模板版本。")
        meta = []
        for index, (number, cells) in enumerate(populated_rows(book[META], 2), 1):
            if number != index:
                raise ValueError("模板的分项工作表与当前版本不一致。")
            meta.append(tuple(cell.value for cell in cells))
        if not meta or meta[0] != (FORMAT, standard_id):
            raise ValueError("工作簿标准或模板版本与当前选择不一致。")
        by_key = {f.key: f for f in formulas}
        mapping = meta[1:]
        if (any(len(pair) != 2 for pair in mapping)
                or len(mapping) != len(by_key)
                or {key for _, key in mapping} != set(by_key)
                or len({title for title, _ in mapping}) != len(mapping)
                or {title for title, _ in mapping} != set(book.sheetnames) - {META}):
            raise ValueError("模板的分项工作表与当前版本不一致。")
        preview = []
        for title, key in mapping:
            formula = by_key[key]
            expected = _headers(formula)
            sheet = book[title]
            heading = sheet.cell(1, 1).value
            rows = populated_rows(sheet, len(expected))
            headers = next((tuple(cell.value for cell in cells) for n, cells in rows if n == 4), ())
            if (heading != formula.title or tuple(headers[:len(expected)]) != expected
                    or any(x is not None for x in headers[len(expected):])):
                raise ValueError(f"{title} 的分项标题、表头或单位已变更。")
            for number, row in rows:
                cells = tuple(cell.value for cell in row)
                if not any(x is not None and x != "" for x in cells):
                    continue
                if any(x is not None for x in cells[len(expected):]):
                    raise ValueError(f"{title} 第 {number} 行含表头以外的数据。")
                label = cells[0]
                if label is not None and (not isinstance(label, str) or label.startswith("=")):
                    raise ValueError(f"{title}!A{number} 请填写明细名称或留空。")
                values = {}
                for column, field in enumerate(formula.fields, 2):
                    value = cells[column-1] if column <= len(cells) else None
                    try:
                        if value is not None and type(value) not in (int, float):
                            raise ValueError(f"{field.label}请使用数值单元格。")
                        coord = f"{get_column_letter(column)}{number}"
                        values[field.key] = field.parse(lexemes.get((title,coord)))
                    except ValueError as exc:
                        raise ValueError(f"{title}!{get_column_letter(column)}{number} {exc}") from exc
                try:
                    amount = formula.calculate(values)
                except ValueError as exc:
                    raise ValueError(f"{title} 第 {number} 行：{exc}") from exc
                preview.append(PreviewRow(formula.title, label or f"第 {number} 行", amount, formula.unit))
        return tuple(preview)
    finally:
        book.close()
