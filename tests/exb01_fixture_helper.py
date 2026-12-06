"""Small Appendix B fixture helpers shared by focused and migrated importer tests."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
from io import BytesIO
from xml.etree import ElementTree

from openpyxl import load_workbook

from packages.core.models import AccountingPeriod, PeriodType
from packages.excel.appendix_b import AppendixBImportContext
from packages.excel.templates import ExcelTemplateService
from packages.standards.carbon_material import FuelPath

_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


def appendix_b_context(*, year: int = 2025, region: str | None = None,
                       enterprise_name: str = "附录B测试企业",
                       fuel_path_overrides=None) -> AppendixBImportContext:
    return AppendixBImportContext(
        period=AccountingPeriod(PeriodType.ANNUAL, date(year, 1, 1), date(year, 12, 31)),
        boundary_confirmed=True, enterprise_name=enterprise_name, region=region,
        fuel_path_overrides=fuel_path_overrides or {"B.2!B4": FuelPath.VOLUME},
        factor_source_overrides=frozenset({"B.8!D4"}),
        factor_source_references={"B.8!D4": "合成测试电力来源说明"},
    )


def write_valid_appendix_b_workbook(
    path: str | Path, *, all_sources: bool = False, template_bytes: bytes | None = None,
) -> Path:
    """Write a master-based workbook; `all_sources=True` fills one complete source row/group each."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if template_bytes is None:
        template_bytes = ExcelTemplateService.default().read_bytes()
    workbook = load_workbook(BytesIO(template_bytes), data_only=False)
    for row in range(4,19):
        workbook["B.2"][f"C{row}"] = "10⁴Nm³" if row in (14,15,16,17) else "t"
    if all_sources:
        fuel = workbook["B.2"]
        fuel["B4"], fuel["C4"], fuel["D4"], fuel["E4"], fuel["I4"], fuel["J4"] = 1, "10⁴Nm³", 0.5, "实测值", 98, "实测值"
        for sheet, assignments in {
            "B.3": {4:(100,90), 5:(100,5), 6:(80,95), 7:(0,0), 8:(0,0), 9:(80,1)},
            "B.4": {4:(40,90), 5:(50,80), 6:(40,5), 7:(50,3), 8:(1,0), 9:(45,92)},
            "B.5": {4:(40,80), 5:(35,90), 6:(40,4), 7:(1,0), 8:(32,95)},
        }.items():
            ws = workbook[sheet]
            for row, (mass, percent) in assignments.items():
                ws[f"D{row}"], ws[f"E{row}"] = mass, percent
        fume = workbook["B.6"]
        for cell, value in {"A3":100,"B3":10,"C3":30,"D3":0.02,"E3":98,"F3":365,"H3":"fixture-source-A","I3":"fixture-stack","J3":"fixture-segment-A","K3":"2025-01-01 00:00:00","L3":"2026-01-01 00:00:00","M3":"d"}.items():
            fume[cell] = value
        fgd = workbook["B.7"]
        fgd["A3"], fgd["B3"], fgd["D3"], fgd["F3"], fgd["J3"] = "脱硫批次A", 2, 90, 95, "缺省值"
        fgd["D4"], fgd["F4"], fgd["J4"] = 10, 90, "缺省值"
        for row in (3,4):
            fgd[f"K{row}"],fgd[f"L{row}"] = "实测值","实测值"
        power = workbook["B.8"]
        power["B3"], power["C3"] = "电网电力", 100
        power["B4"], power["C4"], power["D4"] = "电网电力", 2, 0.5
        heat = workbook["B.9"]
        heat["B3"], heat["C3"], heat["D3"] = "饱和蒸汽", 1000, 1
        heat["B4"], heat["C4"], heat["D4"], heat["G4"] = "饱和蒸汽", 100, 1, 0.12
        # Mixed-source arithmetic fixture uses explicitly supplied known h, not a new physical Golden.
        for row in (3,4):
            heat[f"F{row}"],heat[f"H{row}"] = 2777,"已知焓"
            heat[f"I{row}"] = "缺省值" if row==3 else "实测值"
        heat["J3"] = "边界外"
    workbook.save(target)
    workbook.close()
    return target


def rewrite_numeric_lexeme(path: str | Path, sheet_name: str, cell_reference: str, lexical_value: str) -> None:
    """Rewrite one saved OOXML numeric lexical token without openpyxl normalization."""
    source = Path(path)
    output = BytesIO()
    with ZipFile(source, "r") as original:
        workbook_root = ElementTree.fromstring(original.read("xl/workbook.xml"))
        rels_root = ElementTree.fromstring(original.read("xl/_rels/workbook.xml.rels"))
        targets = {node.attrib["Id"]: node.attrib["Target"] for node in rels_root.findall(f"{{{_PKG_REL_NS}}}Relationship")}
        member = None
        for node in workbook_root.findall(f"{{{_MAIN_NS}}}sheets/{{{_MAIN_NS}}}sheet"):
            if node.attrib["name"] == sheet_name:
                target_member = targets[node.attrib[f"{{{_REL_NS}}}id"]]
                member = target_member.lstrip("/") if target_member.startswith("/") else target_member
                if not member.startswith("xl/"):
                    member = f"xl/{member}"
                break
        if member is None:
            raise AssertionError(f"worksheet not found: {sheet_name}")
        with ZipFile(output, "w", ZIP_DEFLATED) as rewritten:
            for info in original.infolist():
                data = original.read(info.filename)
                if info.filename == member:
                    root = ElementTree.fromstring(data)
                    cell = root.find(f".//{{{_MAIN_NS}}}c[@r='{cell_reference}']")
                    value = cell.find(f"{{{_MAIN_NS}}}v") if cell is not None else None
                    if value is None:
                        raise AssertionError(f"numeric cell not found: {sheet_name}!{cell_reference}")
                    value.text = lexical_value
                    data = ElementTree.tostring(root, encoding="utf-8", xml_declaration=True)
                rewritten.writestr(info, data)
    source.write_bytes(output.getvalue())


def rewrite_worksheet_dimension(
    path: Path, sheet_position: int, reference: str, *, reverse_row: int | None = None,
) -> None:
    """Change the used-range hint and optionally reverse a row's serialized cells."""
    output = BytesIO()
    member = f"xl/worksheets/sheet{sheet_position}.xml"
    with ZipFile(path) as original, ZipFile(output, "w", ZIP_DEFLATED) as rewritten:
        for info in original.infolist():
            data = original.read(info)
            if info.filename == member:
                root = ElementTree.fromstring(data)
                root.find(f"{{{_MAIN_NS}}}dimension").set("ref", reference)
                if reverse_row is not None:
                    row = root.find(f".//{{{_MAIN_NS}}}row[@r='{reverse_row}']")
                    row[:] = list(reversed(row))
                data = ElementTree.tostring(root, encoding="utf-8", xml_declaration=True)
            rewritten.writestr(info, data)
    path.write_bytes(output.getvalue())


__all__ = ["appendix_b_context", "rewrite_numeric_lexeme", "rewrite_worksheet_dimension", "write_valid_appendix_b_workbook"]
