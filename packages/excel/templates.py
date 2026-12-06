"""Approved per-standard Excel resources; downloads always copy verified bytes."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from importlib.resources import files
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from openpyxl import load_workbook
from packages.excel_template_resources import (
    APPROVED_SOURCE_TEMPLATE_SHA256,
    CURRENT_TEMPLATE_VERSION,
    TEMPLATE_IDENTITIES,
)
from packages.infrastructure.export_files import publish_export_file

from packages.standards.carbon_material import STANDARD_ID, STANDARD_VERSION
from .appendix_b_common import _is_appendix_footer_row
from .appendix_b_legacy_structure import LEGACY_HEADER_CELLS, LEGACY_HEADER_MERGES

APPROVED_SOURCE_SHA256 = APPROVED_SOURCE_TEMPLATE_SHA256
APPROVED_TEMPLATE_V2_RESOURCE = TEMPLATE_IDENTITIES["2.0.0"].resource_path
APPROVED_TEMPLATE_V2_SHA256 = TEMPLATE_IDENTITIES["2.0.0"].sha256
APPROVED_TEMPLATE_V3_RESOURCE = TEMPLATE_IDENTITIES["2.1.0"].resource_path
APPROVED_TEMPLATE_V3_SHA256 = TEMPLATE_IDENTITIES["2.1.0"].sha256
APPROVED_TEMPLATE_V4_RESOURCE = TEMPLATE_IDENTITIES["2.2.0"].resource_path
APPROVED_TEMPLATE_V4_SHA256 = TEMPLATE_IDENTITIES["2.2.0"].sha256
APPROVED_TEMPLATE_V5_RESOURCE = TEMPLATE_IDENTITIES["2.3.0"].resource_path
APPROVED_TEMPLATE_V5_SHA256 = TEMPLATE_IDENTITIES["2.3.0"].sha256
APPROVED_TEMPLATE_V6_RESOURCE = TEMPLATE_IDENTITIES["2.4.0"].resource_path
APPROVED_TEMPLATE_V6_SHA256 = TEMPLATE_IDENTITIES["2.4.0"].sha256
APPROVED_TEMPLATE_RESOURCE = TEMPLATE_IDENTITIES[CURRENT_TEMPLATE_VERSION].resource_path
APPROVED_TEMPLATE_SHA256 = TEMPLATE_IDENTITIES[CURRENT_TEMPLATE_VERSION].sha256
APPENDIX_B_SHEETS = tuple(f"B.{number}" for number in range(1, 10))
CURRENT_TEMPLATE_SHEETS = (*APPENDIX_B_SHEETS, "软件补充")


@dataclass(frozen=True, slots=True)
class TemplateCapabilities:
    structured_processes: bool = False
    explicit_fuel_sources: bool = False
    fuel_source_policy: bool = False
    direct_calculated_fuel: bool = False
    material_basis: bool = False
    explicit_fgd_ratios: bool = False
    segmented_fume: bool = False
    heat_sources: bool = False
    external_supplement: bool = False


# A template keeps the capabilities introduced by older supported layouts.
_TEMPLATE_CAPABILITIES = {"1.0.0": TemplateCapabilities()}
_capabilities = {}
for _version, _identity in TEMPLATE_IDENTITIES.items():
    if _identity.added_capability:
        _capabilities[_identity.added_capability] = True
    _TEMPLATE_CAPABILITIES[_version] = TemplateCapabilities(**_capabilities)


def template_capabilities(version: str) -> TemplateCapabilities:
    try:
        return _TEMPLATE_CAPABILITIES[version]
    except KeyError:
        raise ValueError(f"未登记的Excel模板版本：{version}") from None


@dataclass(frozen=True, slots=True)
class ExcelTemplate:
    standard_id: str
    standard_version: str
    template_id: str
    template_version: str
    resource_path: str
    sha256: str

    @property
    def approved_master_path(self):
        return files("resources").joinpath(self.resource_path)


APPENDIX_B_TEMPLATE = ExcelTemplate(
    STANDARD_ID, STANDARD_VERSION,
    "GHGTOOL_GBT_32151_34_2024_APPENDIX_B", CURRENT_TEMPLATE_VERSION,
    APPROVED_TEMPLATE_RESOURCE, APPROVED_TEMPLATE_SHA256,
)


@dataclass(frozen=True, slots=True)
class _SheetStructure:
    name: str
    cells: tuple[tuple[str, object], ...]
    merges: frozenset[str]
    header_end: int | None
    max_row: int
    max_column: int


@dataclass(frozen=True, slots=True)
class _ReferenceStructure:
    sheets: tuple[_SheetStructure, ...]
    fgd_identities: tuple[tuple[object, object], ...]


@lru_cache(maxsize=len(TEMPLATE_IDENTITIES))
def _reference_structure(content: bytes) -> _ReferenceStructure:
    # Cache extracted immutable structure, keyed by freshly verified master bytes.
    reference = load_workbook(BytesIO(content), data_only=False)
    try:
        sheets = []
        supplement = "软件补充"
        names = APPENDIX_B_SHEETS + ((supplement,) if supplement in reference else ())
        for name in names:
            approved = reference[name]
            header_end = None if name == supplement else (3 if name in {"B.2", "B.3", "B.4", "B.5"} else 2)
            editable = {"B4", "B5", "B6", "B10", "B11"} if name == supplement else set()
            cells = tuple(
                (cell.coordinate, cell.value)
                for row in approved.iter_rows(max_row=header_end)
                for cell in row if cell.coordinate not in editable
            )
            merges = frozenset(
                str(area) for area in approved.merged_cells.ranges
                if header_end is None or area.min_row <= header_end
            )
            sheets.append(_SheetStructure(name, cells, merges, header_end, approved.max_row, approved.max_column))
        fgd = reference["B.7"]
        stop = next((row for row in range(3, fgd.max_row + 1) if _is_appendix_footer_row(fgd, row)),
                    fgd.max_row + 1)
        return _ReferenceStructure(
            tuple(sheets), tuple((fgd[f"C{row}"].value, fgd[f"I{row}"].value) for row in range(3, stop)),
        )
    finally:
        reference.close()


def read_registered_template(version: str) -> bytes:
    identity = TEMPLATE_IDENTITIES[version]
    content = files("resources").joinpath(identity.resource_path).read_bytes()
    if sha256(content).hexdigest() != identity.sha256:
        raise ValueError(f"旧版 {version} Excel 模板校验失败，无法安全读取该版本工作簿。")
    return content


class ExcelTemplateService:
    """Small explicit registry, with no template generation or business formulas."""

    def __init__(self, templates: tuple[ExcelTemplate, ...] = (APPENDIX_B_TEMPLATE,)):
        self._templates = {item.standard_id: item for item in templates}
        if len(self._templates) != len(templates):
            raise ValueError("同一标准不能登记多个当前正式模板。")

    @classmethod
    def default(cls) -> "ExcelTemplateService":
        return cls()

    def get(self, standard_id: str = STANDARD_ID) -> ExcelTemplate:
        try:
            return self._templates[standard_id]
        except KeyError as exc:
            raise ValueError("此标准尚未登记经批准的 Excel 模板。") from exc

    def read_bytes(self, standard_id: str = STANDARD_ID) -> bytes:
        template = self.get(standard_id)
        content = template.approved_master_path.read_bytes()
        if sha256(content).hexdigest() != template.sha256:
            raise ValueError("正式 Excel 模板校验失败，请重新安装完整软件。")
        return content

    def copy_to(self, target: str | Path, standard_id: str = STANDARD_ID, *, overwrite: bool = True) -> Path:
        # Read and verify before touching the destination. Never re-save with openpyxl.
        content = self.read_bytes(standard_id)
        destination = Path(target)
        if destination.suffix.lower() != ".xlsx":
            raise ValueError("模板文件必须使用 .xlsx 扩展名。")
        master = self.get(standard_id).approved_master_path
        if isinstance(master, Path) and destination.resolve() == master.resolve():
            raise ValueError("不能覆盖软件内的正式模板资源。")
        temporary_path = None
        try:
            with NamedTemporaryFile(dir=destination.parent, suffix=".xlsx", delete=False) as handle:
                temporary_path = Path(handle.name)
                handle.write(content)
            publish_export_file(temporary_path, destination, overwrite=overwrite)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
        return destination

    def validate_structure(self, workbook, standard_id: str = STANDARD_ID) -> str:
        """Recognize approved headers while allowing inserted business data rows.

        Filled workbooks have their own hash. Formatting changes from Excel/WPS
        are allowed; fixed headers and their column grouping must remain intact.
        """
        if standard_id != STANDARD_ID:
            raise ValueError("此标准尚未实现正式 Excel 输入映射。")
        if tuple(workbook.sheetnames) not in (APPENDIX_B_SHEETS, CURRENT_TEMPLATE_SHEETS):
            raise ValueError("工作簿必须保留原顺序的 B.1 至 B.9；新版另有软件补充页。")
        has_supplement = tuple(workbook.sheetnames) == CURRENT_TEMPLATE_SHEETS
        is_v21 = (
            workbook["B.2"]["M2"].value == "名称类型"
            and workbook["B.2"]["N2"].value == "FCh来源"
            and workbook["B.7"]["I2"].value == "名称类型"
            and workbook["B.7"]["J2"].value == "因子来源"
        )
        # Inserting approved activity rows moves the protected footer. Version
        # identity follows its text, not the original absolute row number.
        notes = tuple(value for (value,) in workbook["B.2"].iter_rows(
            min_row=20, min_col=1, max_col=1, values_only=True) if isinstance(value, str))
        is_v23 = is_v21 and any(note.startswith("燃料输入规则 V5：") for note in notes)
        is_v22 = is_v21 and any(note.startswith(
            "来源栏用于确认参数来源；缺省值须有当前期间适用的 Resolver 绑定。") for note in notes)
        if is_v23 and is_v22:
            raise ValueError("B.2包含冲突的模板版本说明，请使用一个完整的正式模板版本。")
        is_v20 = (
            workbook["B.2"]["M2"].value == "名称类型"
            and workbook["B.7"]["I2"].value == "名称类型"
        )
        if not is_v21 and not is_v20:
            for name in APPENDIX_B_SHEETS:
                sheet = workbook[name]
                if sheet.sheet_state != "visible":
                    raise ValueError(f"{name} 工作表必须保持可见。")
                for coordinate,value in LEGACY_HEADER_CELLS[name].items():
                    if sheet[coordinate].value != value:
                        raise ValueError(f"{name}!{coordinate} 表头与已登记模板版本不一致。")
                end = 3 if name in {"B.2","B.3","B.4","B.5"} else 2
                actual = sorted(str(a) for a in sheet.merged_cells.ranges if a.min_row <= end)
                if actual != LEGACY_HEADER_MERGES[name]:
                    raise ValueError(f"{name} 表头合并区域与已登记模板版本不一致。")
                width = max(sheet[coordinate].column for coordinate in LEGACY_HEADER_CELLS[name])
                if any(c.value is not None for row in sheet.iter_rows(max_row=end,min_col=width+1) for c in row):
                    raise ValueError(f"{name} 存在未登记的新增表头，请使用软件当前模板。")
            return "1.0.0"
        is_v24 = is_v23 and workbook["B.3"]["I3"].value == "质量基准"
        v25_markers = [any(isinstance(row[0].value, str) and row[0].value.startswith("材料输入规则 V7（2.5.0）：")
                           for row in workbook[name].iter_rows(min_col=1, max_col=1)) for name in ("B.3", "B.4", "B.5")]
        if any(v25_markers) and (not all(v25_markers) or not is_v24):
            raise ValueError("材料说明包含冲突模板版本，请使用完整受控模板。")
        v26 = workbook["B.7"]["K2"].value == "含量来源" and workbook["B.7"]["L2"].value == "转化率来源"
        has_v26_note = any(isinstance(row[0].value, str) and row[0].value.startswith("数据提示：脱硫输入规则 V8（2.6.0）")
                           for row in workbook["B.7"].iter_rows(min_col=1, max_col=1))
        partial_v26_headers = any(workbook["B.7"][cell].value is not None for cell in ("K2", "L2", "M2"))
        if v26 != has_v26_note or (partial_v26_headers and not v26) or (v26 and not all(v25_markers)):
            raise ValueError("脱硫来源栏与模板说明版本冲突。")
        v27 = workbook["B.6"]["H2"].value == "排放源编号"
        has_v27_note = any(isinstance(row[0].value,str) and row[0].value.startswith("数据提示：烟气分段输入规则 V9（2.7.0）") for row in workbook["B.6"].iter_rows(min_col=1,max_col=1))
        partial_v27 = any(workbook["B.6"][f"{col}2"].value is not None for col in "HIJKLM")
        if v27 != has_v27_note or (partial_v27 and not v27) or (v27 and not v26):
            raise ValueError("烟气分段表头与模板说明版本冲突。")
        v28 = workbook["B.9"]["H2"].value == "焓值方式"
        has_v28_note = any(isinstance(row[0].value, str) and row[0].value.startswith("数据提示：热力输入规则 V10（2.8.0）")
                           for row in workbook["B.9"].iter_rows(min_col=1,max_col=1))
        partial_v28 = any(workbook["B.9"][f"{col}2"].value is not None for col in "HIJKL")
        if v28 != has_v28_note or (partial_v28 and not v28) or (v28 and not v27):
            raise ValueError("热力来源/边界表头与模板说明版本冲突。")
        if has_supplement and not v28:
            raise ValueError("软件补充页必须与完整新版标准九表配套。")
        markers = {
            "name_types": is_v20,
            "explicit_sources": is_v21,
            "source_policy": is_v22,
            "direct_calculation": is_v23,
            "material_basis": is_v24,
            "material_notes": all(v25_markers),
            "fgd_sources": v26,
            "fume_segments": v27,
            "heat_sources": v28,
            "supplement": has_supplement,
        }
        # Later layouts retain earlier markers.
        template_version = next(
            version for version, identity in reversed(TEMPLATE_IDENTITIES.items()) if markers[identity.marker]
        )
        if has_supplement:
            reference_bytes = self.read_bytes(standard_id)
        else:
            reference_bytes = read_registered_template(template_version)
        reference = _reference_structure(reference_bytes)
        if has_supplement and all(sheet.name != "软件补充" for sheet in reference.sheets):
            raise ValueError("已登记模板缺少软件补充页。")
        for approved in reference.sheets:
            name = approved.name
            if name == "软件补充" and not has_supplement:
                continue
            sheet = workbook[name]
            if sheet.sheet_state != "visible":
                message = "软件补充页必须保持可见。" if name == "软件补充" else f"{name} 工作表必须保持可见。"
                raise ValueError(message)
            for coordinate, expected in approved.cells:
                if sheet[coordinate].value != expected:
                    description = "固定说明" if name == "软件补充" else "表头"
                    raise ValueError(f"{name}!{coordinate} {description}与正式模板不一致。")
            merges = {
                str(area) for area in sheet.merged_cells.ranges
                if approved.header_end is None or area.min_row <= approved.header_end
            }
            if merges != approved.merges:
                message = "软件补充页合并区域与正式模板不一致。" if name == "软件补充" else f"{name} 表头合并区域与正式模板不一致。"
                raise ValueError(message)
            if name == "软件补充" and (sheet.max_row > approved.max_row or sheet.max_column > approved.max_column):
                raise ValueError("软件补充页存在未登记的表外单元格。")
        return template_version

    def fgd_template_identities(self) -> tuple[tuple[object, object], ...]:
        return _reference_structure(self.read_bytes()).fgd_identities
