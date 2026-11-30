"""Verify the fixed gypsum package from its Excel template through saved Word output."""

from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from openpyxl import load_workbook

from apps.carbon_accounting_desktop.config import AppConfig
from packages.application.enterprise_workbook import template_tables
from packages.application.project_workspaces import ProjectWorkspaceService
from packages.application.reporting import build_saved_record_report
from packages.application.standard_profiles import BUILDING_GYPSUM_IDENTITY, standard_registry_for_profile
from packages.application.standard_registry import StandardRuntime
from packages.infrastructure.reporting import render_report_docx
from packages.persistence import SQLiteProjectWorkspaceRepository, SQLiteRecordRepository
from packages.standards.national_default_factors import ASSET_NAME
from packages.persistence.catalog_queries_factory import create_catalog_query_service


ENTERPRISE = "建筑石膏核算验证企业"
EXPECTED_TOTAL = Decimal("5.30")


def _fill_template(path: Path, spec: dict, *, legacy_electricity: bool = False) -> None:
    # 5 tCO₂ (fuel) + 3 GJ × an explicitly measured 0.1 = 5.30 tCO₂.
    # The 7 MWh output must appear in its own disclosure without reducing the total.
    inputs = {
        "verified_components": {"fuel": 5, "fuel_factor_basis": "核算报告：合成燃料报告｜燃料表第1行｜合成检测及计算明细"},
        "heat_in": {"amount": 3, "factor": 0.1, "factor_factor_basis": "实测：合成供热计量报告及批次"},
        "reported_exports": {"electricity": 7},
    }
    if legacy_electricity:
        inputs["power_in"] = {"amount": 12, "factor": 0.4}
    workbook = load_workbook(path)
    try:
        header = workbook["企业信息"]
        for row, value in enumerate((2026, ENTERPRISE, "是"), 2):
            header.cell(row, 2, value)
        for key, sheet, _, fields in template_tables(spec):
            if key in inputs:
                workbook[sheet].append([inputs[key].get(name) for name, _, _ in fields])
        workbook.save(path)
    finally:
        workbook.close()


def verify_gypsum(report_path: Path) -> dict:
    registry = standard_registry_for_profile("building-gypsum")
    if tuple(item.identity for item in registry.implementations) != (BUILDING_GYPSUM_IDENTITY,):
        raise RuntimeError("石膏独立包含有其他核算版次。")
    catalog = create_catalog_query_service(AppConfig().resolved_catalog_database(), standard_registry=registry)
    standard_id, version = BUILDING_GYPSUM_IDENTITY

    with TemporaryDirectory(prefix="青舟石膏验证-") as directory:
        root = Path(directory)
        record_path = root / "records.sqlite"
        project_path = root / "projects.sqlite"
        records = SQLiteRecordRepository(record_path)
        projects = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(project_path, standard_registry=registry))
        runtime = StandardRuntime(catalog, records, registry=registry)
        adapter = runtime.excel(standard_id, version)
        project = projects.new_workspace("石膏验证项目", standard_id=standard_id, standard_version=version)
        unit, = project.units
        workbook_path = root / "石膏案例.xlsx"
        old_workbook = root / "石膏旧因子案例.xlsx"
        adapter.write_template(old_workbook)
        _fill_template(old_workbook, adapter.spec, legacy_electricity=True)
        rejected = adapter.import_preview(old_workbook, unit.unit_id)
        if (not rejected.blocked or rejected.record is not None or records.list_all()
                or not any("取值依据" in problem.message and "购入电力" in problem.message
                           for problem in rejected.problems)):
            raise RuntimeError(f"石膏独立包未正确阻止无来源的旧购电因子：{rejected.problems}")
        adapter.write_template(workbook_path)
        _fill_template(workbook_path, adapter.spec)
        preview = adapter.import_preview(workbook_path, unit.unit_id)
        if (not preview.successful or preview.record is not None or records.list_all()
                or preview.result.total_amount != EXPECTED_TOTAL):
            raise RuntimeError(f"石膏独立包 Excel 预览核验失败：{preview.problems}")
        canonical = adapter.read_input(workbook_path, unit.unit_id)
        projects.save(replace(project, units=(replace(unit, canonical_input=canonical),)))
        workbook_path.unlink()
        saved = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(
            project_path, standard_registry=registry,
        )).get(project.project_id)
        _, formal, _ = runtime.services(standard_id, version)
        attempt = formal.calculate(saved.units[0].canonical_input)
        if not attempt.successful:
            raise RuntimeError(f"石膏独立包正式核算失败：{attempt.problems}")

        reopened = SQLiteRecordRepository(record_path)
        record, = reopened.list_all()
        if (record.record_id != attempt.record.record_id
                or (record.standard_id, record.standard_version) != BUILDING_GYPSUM_IDENTITY
                or record.calculation_result.total_amount != EXPECTED_TOTAL):
            raise RuntimeError("石膏独立包冻结记录与正式结果不一致。")
        report = render_report_docx(build_saved_record_report(reopened, record, standard_registry=registry))
        with report_path.open("xb") as stream:
            stream.write(report)

    document = Document(report_path)
    expected_rows = {"企业合计": (EXPECTED_TOTAL, "tCO₂"), "输出电量": (Decimal(7), "MWh")}
    actual_rows = {}
    for table in document.tables:
        for row in table.rows:
            values = [cell.text for cell in row.cells]
            if len(values) == 3 and values[0] in expected_rows:
                actual_rows[values[0]] = (Decimal(values[1]), values[2])
    if actual_rows != expected_rows:
        raise RuntimeError("石膏独立包 Word 缺少企业合计或输出电量单报。")
    return {
        "standard_id": record.standard_id,
        "standard_version": record.standard_version,
        "record_id": record.record_id,
        "total": str(record.calculation_result.total_amount),
        "unit": record.calculation_result.total_unit,
        "word": report_path.name,
        "unverified_legacy_power_blocked": True,
        "national_factors_sha256": sha256(files("packages.standards").joinpath(ASSET_NAME).read_bytes()).hexdigest(),
    }
