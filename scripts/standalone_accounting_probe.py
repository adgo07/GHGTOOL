"""Exercise the packaged Excel, IF97, project, record and Word dependencies."""
from dataclasses import replace
from datetime import date
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from openpyxl import load_workbook

from apps.carbon_accounting_desktop.config import AppConfig
from packages.application.catalog_queries import CatalogQueryService
from packages.application.project_workspaces import ProjectWorkspaceService
from packages.application.reporting import build_saved_record_report
from packages.application.standard_registry import StandardRuntime
from packages.core.models import AccountingPeriod, PeriodType
from packages.infrastructure.reporting import render_report_docx
from packages.persistence import SQLiteCatalogRepository, SQLiteProjectWorkspaceRepository, SQLiteRecordRepository


def verify_accounting() -> dict:
    catalog = CatalogQueryService(SQLiteCatalogRepository(AppConfig().resolved_catalog_database()))
    with TemporaryDirectory(prefix="青舟核算验证-") as directory:
        root = Path(directory)
        records = SQLiteRecordRepository(root / "records.sqlite")
        projects = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(root / "projects.sqlite"))
        runtime = StandardRuntime(catalog, records)
        standard_id = "gbt_32151_34_2024"
        adapter = runtime.excel(standard_id)
        workbook = load_workbook(BytesIO(adapter.templates.read_bytes()))
        path = root / "蒸汽案例.xlsx"
        try:
            for cell, value in {"B3": "过热蒸汽", "C3": 1, "D3": 0.0035, "E3": 26.85,
                                "H3": "自动物性", "I3": "缺省值", "J3": "边界外"}.items():
                workbook["B.9"][cell] = value
            workbook.save(path)
        finally:
            workbook.close()
        context = adapter.context(period=AccountingPeriod(PeriodType.ANNUAL, date(2026, 1, 1), date(2026, 12, 31)),
                                  enterprise_name="蒸汽核算验证企业", boundary_confirmed=True)
        preview = adapter.import_preview(path, context)
        unit, = preview.units
        if not unit.can_calculate or records.list_all():
            raise RuntimeError(f"独立包 Excel 蒸汽预览失败：{unit.errors}")
        project = projects.new_workspace("蒸汽验证项目")
        projects.save(replace(project, units=(replace(project.units[0], canonical_input=unit.input_value),)))
        path.unlink()
        saved = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(root / "projects.sqlite")).get(project.project_id)
        _, formal, _ = runtime.services(standard_id)
        outcome = formal.calculate(saved.units[0].canonical_input)
        if not outcome.successful:
            raise RuntimeError(f"独立包正式核算失败：{outcome.problems}")
        reopened = SQLiteRecordRepository(root / "records.sqlite")
        record, = reopened.list_all()
        report = render_report_docx(build_saved_record_report(reopened, record))
        with ZipFile(BytesIO(report)) as archive:
            xml = archive.read("word/document.xml").decode("utf-8")
        return {"standard_id": record.standard_id, "catalog_count": len(catalog.search_standards()),
                "total": str(record.calculation_result.total_amount),
                "unit": record.calculation_result.total_unit, "word_has_if97": "IF97" in xml}
