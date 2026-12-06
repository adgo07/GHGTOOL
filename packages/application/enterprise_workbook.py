"""Enterprise input templates. The import result is canonical and remains a preview."""
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException

from packages.excel.ingress import load_input_workbook, read_worksheet_numeric_lexemes
from packages.standards.industry_electricity_scope import PROOF_COLUMN, SCOPE_COLUMNS
from packages.standards.industry_factor_policy import FACTOR_BASIS_HELP, FACTOR_BASIS_SUFFIX, annual_factor_form
from packages.standards.industry_formula import POLICY

from .annual_input_copy import (
    ACTIVITY_ROWS_HINT, ENTERPRISE_NAME_HINT, GUIDE_SHEET, POWER_FUEL_BASIS_HINT, ROW_DETAILS_HINT, ROW_SOURCE_HINT,
    annual_field_label, gwp_guidance, table_guidance,
)
from .enterprise_accounting import COMMON_FIELDS, EnterpriseInput, industry_module
from .industry_review import numeric_formula_fields
from .industry_workbook import save_workbook


LEGACY_ENTERPRISE_TEMPLATE = "ghgtool.enterprise.v1"
EXTENDED_ENTERPRISE_TEMPLATE = "ghgtool.enterprise.v2"
SOURCE_AWARE_ENTERPRISE_TEMPLATE = "ghgtool.enterprise.v3"


@dataclass(frozen=True, slots=True)
class WorkbookNumericProblem:
    sheet: str
    cell: str
    excel_row: int
    field_key: str
    field_label: str
    original: str
    message: str
    table_key: str | None
    input_row: int | None
    blocks_import: bool = False


def _value_with_diagnostics(cell, sheet, lexemes, field, numeric_fields, problems, *, table=None, input_row=None):
    def report(message, original, *, blocks_import=False):
        problems.append(WorkbookNumericProblem(sheet, cell.coordinate, cell.row, field[0], annual_field_label(field),
                                              original, message, table, input_row, blocks_import))

    is_numeric = field in numeric_fields or (table is None and field[0] == "year")
    try:
        value = _value(cell, sheet, lexemes)
    except ValueError:
        if not is_numeric:
            raise
        raw = getattr(cell.value, "text", cell.value)
        report("请在工作簿中填写可读取的数值。", str(raw), blocks_import=True)
        return ""
    if value and is_numeric:
        try:
            if table is None and field[0] == "year":
                date(int(value), 1, 1)
            else:
                POLICY.parse(value)
        except ValueError:
            hint = "请填写公历年份，例如 2025。" if table is None and field[0] == "year" else "请填写数值，例如 12.5。"
            report(hint, cell.value if isinstance(cell.value, str) else value)
    return value


def _label(field):
    _, label, unit = field
    return f"{label}（{unit}）" if unit else label


def template_tables(spec):
    for i, (key, (label, fields)) in enumerate(spec["tables"].items(), 1):
        safe_label = re.sub(r"[\\/:*?\[\]]", "、", label)
        yield key, f"{i} {safe_label}"[:31], label, fields


def _add_choice_validation(sheet, target, field, choices):
    validation = DataValidation(type="list", formula1='"' + ",".join(choices) + '"',
                                allow_blank=True, showErrorMessage=True)
    validation.error = f"请从列表中选择{field[1]}。"
    sheet.add_data_validation(validation)
    validation.add(target)


def _write_guide(book, standard_id, spec):
    guide = book.create_sheet(GUIDE_SHEET)
    guide.append([GUIDE_SHEET])
    guide.append([ENTERPRISE_NAME_HINT])
    guide.append([ACTIVITY_ROWS_HINT])
    fields = {key for _, columns in spec["tables"].values() for key, _, _ in columns}
    if "id" in fields:
        guide.append([ROW_DETAILS_HINT])
    if "source_note" in fields:
        guide.append([ROW_SOURCE_HINT])
    if gwp_hint := gwp_guidance(spec):
        guide.append([gwp_hint])
    header_fields = {key for key, _, _ in spec["headers"]}
    if any(key.endswith(FACTOR_BASIS_SUFFIX) for key in fields | header_fields):
        guide.append(["因子取值依据示例"])
        for example in FACTOR_BASIS_HELP.splitlines():
            guide.append([example])
        guide.append(["冒号后填写实际依据，需列多项时用竖线“｜”分隔。试算预览会提示本项可用的格式。"])
        if standard_id == "gbt_32151_1_2015":
            guide.append([POWER_FUEL_BASIS_HINT])
    industry_notes = dict.fromkeys(table_guidance(standard_id, key) for key in spec["tables"])
    for note in filter(None, industry_notes):
        guide.append([note])
    guide.column_dimensions["A"].width = 105
    for (cell,) in guide.rows:
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        guide.row_dimensions[cell.row].height = 36
    guide["A1"].font = Font(bold=True, color="295E76")


def write_enterprise_template(path, standard_id, spec, *, overwrite: bool = True):
    spec = annual_factor_form(standard_id, spec)
    book=Workbook()
    try:
        header=book.active
        header.title="企业信息"
        header.append([spec["title"],"年度企业核算"])
        header["A1"].comment = Comment("因子取值依据的填写示例见“填写说明”工作表。", "青舟温室气体排放核算")
        for field in (*COMMON_FIELDS,*spec["headers"]):
            header.append([annual_field_label(field)])
            choices = spec.get("field_choices", {}).get(field[0])
            if choices:
                _add_choice_validation(header, f"B{header.max_row}", field, choices)
        header.column_dimensions["A"].width=70
        header.column_dimensions["B"].width=32
        for _,title,label,fields in template_tables(spec):
            sheet=book.create_sheet(title)
            sheet.append([label])
            sheet.append([annual_field_label(field) for field in fields])
            sheet.freeze_panes="A3"
            for i,field in enumerate(fields,1):
                choices = spec.get("field_choices", {}).get(field[0])
                if choices:
                    column = get_column_letter(i)
                    _add_choice_validation(sheet, f"{column}3:{column}1048576", field, choices)
                sheet.cell(2,i).font=Font(bold=True,color="295E76")
                sheet.column_dimensions[get_column_letter(i)].width=min(62,max(20,len(annual_field_label(field))*2))
        meta=book.create_sheet("_template")
        meta.append([SOURCE_AWARE_ENTERPRISE_TEMPLATE, standard_id])
        meta.sheet_state="hidden"
        _write_guide(book, standard_id, spec)
        save_workbook(book, Path(path), overwrite=overwrite)
    finally:
        book.close()


def _value(cell,title,lexemes):
    if cell.data_type in ("f","e"):
        raise ValueError(f"{title}!{cell.coordinate} 请输入数值或文字。")
    if cell.value is None:
        return ""
    if isinstance(cell.value,bool):
        return "是" if cell.value else "否"
    if not isinstance(cell.value,(int,float,str)):
        raise ValueError(f"{title}!{cell.coordinate} 不支持此单元格类型。")
    if isinstance(cell.value,(float,int)):
        try:
            return lexemes[(title,cell.coordinate)]
        except KeyError as exc:
            raise ValueError(f"{title}!{cell.coordinate} 无法读取原始十进制数值。") from exc
    return cell.value.strip()


def _populated_rows(sheet, width):
    """Read allocated cells without expanding the rectangle up to the last style or value."""
    rows = {}
    # Normal-mode openpyxl exposes allocated cells in _cells. iter_rows() creates
    # every missing cell, including those between widely separated business rows.
    for (number, column), cell in sheet._cells.items():
        if cell.value is not None:
            rows.setdefault(number, {})[column] = cell
    for number in sorted(rows):
        cells = rows[number]
        row = [sheet.cell(number, column) for column in range(1, width + 1)]
        # Callers reject any populated column beyond the schema width.
        if max(cells) > width:
            row.append(cells[max(cells)])
        yield number, row


def _matching_fields(headings, current, legacy):
    labels = [cell.value for cell in headings]
    while labels and labels[-1] is None:
        labels.pop()
    previous_labels = {
        PROOF_COLUMN[0]: _label(PROOF_COLUMN),
        "fluorinated_product": "采用国家库时的实际含氟产品",
    }
    for fields in (current, legacy):
        if fields and len(labels) == len(fields) and all(
            label in (_label(field), annual_field_label(field), previous_labels.get(field[0], _label(field)))
            for label, field in zip(labels, fields)
        ):
            return fields
    return None


def read_enterprise_template(path,standard_id,spec,*,numeric_problems=None):
    formula_spec = spec
    if numeric_problems is not None:
        numeric_fields = numeric_formula_fields(standard_id)
    try:
        source=Path(path).read_bytes()
        lexemes=read_worksheet_numeric_lexemes(source)
        book=load_input_workbook(source)
    except (BadZipFile,InvalidFileException,KeyError) as exc:
        raise ValueError("无法读取企业输入工作簿。") from exc
    try:
        base_sheets = {"企业信息", "_template"}
        if not base_sheets.issubset(book.sheetnames):
            raise ValueError("企业模板的标准、版本或工作表不匹配。")
        metadata = dict(_populated_rows(book["_template"], 2))
        if metadata.keys() != {1}:
            raise ValueError("企业模板的标准、版本或工作表不匹配。")
        declared = tuple(cell.value for cell in metadata[1])
        source_aware = declared == (SOURCE_AWARE_ENTERPRISE_TEMPLATE, standard_id)
        if source_aware:
            spec = annual_factor_form(standard_id, spec)
        sheets = list(template_tables(spec))
        omitted = set(spec.get("legacy_omitted_tables", ()))
        legacy = declared == (LEGACY_ENTERPRISE_TEMPLATE, standard_id)
        if legacy:
            sheets = [sheet for sheet in sheets if sheet[0] not in omitted]
        elif not source_aware and (not omitted or declared != (EXTENDED_ENTERPRISE_TEMPLATE, standard_id)):
            raise ValueError("企业模板的标准、版本或工作表不匹配。")
        actual_sheets = set(book.sheetnames) - {GUIDE_SHEET}
        if actual_sheets != base_sheets | {sheet[1] for sheet in sheets}:
            raise ValueError("企业模板的标准、版本或工作表不匹配。")
        main = dict(_populated_rows(book["企业信息"], 2))
        first = main.pop(1, ())
        if tuple(cell.value for cell in first[:2]) != (spec["title"], "年度企业核算") or any(cell.value is not None for cell in first[2:]):
            raise ValueError("企业信息表的行业不匹配。")
        header={}
        for number, field in enumerate((*COMMON_FIELDS, *spec["headers"]), 2):
            row = main.pop(number, ())
            if legacy and not row and field[0] in spec.get("legacy_omitted_headers", ()):
                header[field[0]] = ""
                continue
            if (not row or row[0].value not in (_label(field), annual_field_label(field))
                    or any(c.value is not None for c in row[2:])):
                raise ValueError(f"企业信息表的{field[1]}或单位已变更。")
            value = ""
            if len(row) > 1:
                if numeric_problems is None:
                    value = _value(row[1], "企业信息", lexemes)
                else:
                    value = _value_with_diagnostics(row[1], "企业信息", lexemes, field, numeric_fields, numeric_problems)
            header[field[0]] = value
        if main:
            raise ValueError("企业信息表含无法识别的数据。")
        if header["scope_confirmed"] not in ("是","否",""):
            raise ValueError("边界确认请填写是或否。")
        header["scope_confirmed"]=header["scope_confirmed"]=="是"
        if source_aware:
            known = {field for field, _, _ in (*COMMON_FIELDS, *formula_spec["headers"])}
            header = {field: value for field, value in header.items() if field in known or value != ""}
        tables={}
        for key,title,label,fields in sheets:
            rows = dict(_populated_rows(book[title], len(fields)))
            first = rows.pop(1, ())
            headings = rows.pop(2, ())
            legacy_fields = spec.get("legacy_table_fields", {}).get(key) if legacy else None
            added_columns = set(spec.get("legacy_optional_table_columns", {}).get(key, ()))
            if source_aware:
                added_columns.update(SCOPE_COLUMNS)
            if added_columns and legacy_fields is None:
                legacy_fields = tuple(field for field in fields if field[0] not in added_columns)
            fields = _matching_fields(headings, fields, legacy_fields)
            if (not first or first[0].value != label or any(cell.value is not None for cell in first[1:])
                    or fields is None):
                raise ValueError(f"{title} 的表头或单位不匹配。")
            items=[]
            known = {field for field, _, _ in formula_spec["tables"][key][1]}
            for number, row in rows.items():
                if any(c.value is not None for c in row[len(fields):]):
                    raise ValueError(f"{title} 第 {number} 行含未知数据列。")
                if numeric_problems is None:
                    values = {field[0]: _value(cell, title, lexemes) for field, cell in zip(fields, row)}
                else:
                    values = {
                        field[0]: _value_with_diagnostics(cell, title, lexemes, field, numeric_fields, numeric_problems,
                                                         table=key, input_row=len(items))
                        for field, cell in zip(fields, row)
                    }
                items.append({field: value for field, value in values.items() if field in known or value != ""})
            tables[key]=items
        return header,tables
    finally:
        book.close()

class EnterpriseWorkbookAdapter:
    """Registered workbook entry point for one exact industry edition."""

    def __init__(self, standard_id, preview, *, implementation=None):
        self.standard_id = standard_id
        self._formula_spec = (implementation() if implementation else industry_module(standard_id)).FORM_SPEC
        self.spec = annual_factor_form(standard_id, self._formula_spec)
        self.preview = preview

    def write_template(self, path, *, overwrite: bool = True):
        write_enterprise_template(path, self.standard_id, self._formula_spec, overwrite=overwrite)

    def read_input(self, path, input_id):
        header, tables = read_enterprise_template(path, self.standard_id, self._formula_spec)
        return EnterpriseInput.make(self.standard_id, input_id, header, tables)

    def read_input_with_diagnostics(self, path, input_id):
        problems = []
        header, tables = read_enterprise_template(path, self.standard_id, self._formula_spec, numeric_problems=problems)
        if any(problem.blocks_import for problem in problems):
            return None, tuple(problems)
        return EnterpriseInput.make(self.standard_id, input_id, header, tables), tuple(problems)

    def import_preview(self, path, input_id):
        return self.preview.calculate(self.read_input(path, input_id))
