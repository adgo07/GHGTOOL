"""Exercise the packaged Excel, IF97, project, record and Word dependencies."""
from dataclasses import replace
from datetime import date
from decimal import Decimal
from hashlib import sha256
from importlib.resources import files
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from openpyxl import load_workbook

from apps.carbon_accounting_desktop.config import AppConfig
from packages.application.catalog_queries import CatalogQueryService, NATIONAL_REFERENCE_SOURCE_ID
from packages.application.project_workspaces import ProjectWorkspaceService
from packages.application.reporting import build_saved_record_report
from packages.application.standard_profiles import CARBON_MATERIAL_IDENTITY, standard_registry_for_profile
from packages.application.standard_registry import StandardRuntime
from packages.core.models import AccountingPeriod, PeriodType
from packages.infrastructure.reporting import render_report_docx
from packages.persistence import SQLiteCatalogRepository, SQLiteProjectWorkspaceRepository, SQLiteRecordRepository
from packages.standards.national_default_factors import ASSET_NAME


def verify_accounting(profile: str = "full") -> dict:
    registry = standard_registry_for_profile(profile)
    catalog = CatalogQueryService(
        SQLiteCatalogRepository(AppConfig().resolved_catalog_database()), standard_registry=registry,
    )
    reference_rows = {
        row.key: row for row in catalog.search_reference_library(source_id=NATIONAL_REFERENCE_SOURCE_ID)
    }
    nationwide_electricity = reference_rows.get("ncsc-2026-elec-2023-national-average")
    reference_coal = reference_rows.get("NCSC-2026-OTHER-COAL-POWER-CO2")
    national_catalog_checks = {
        "bound_2023_electricity": (
            nationwide_electricity is not None and nationwide_electricity.national_entry is not None
            and nationwide_electricity.national_entry_bound and nationwide_electricity.value_text == "0.5306"
            and nationwide_electricity.national_entry.factor_year == 2023
        ),
        "unbound_coal_reference": (
            reference_coal is not None and reference_coal.national_entry is not None
            and not reference_coal.national_entry_bound and reference_coal.value_text == "96.2"
        ),
    }
    with TemporaryDirectory(prefix="青舟核算验证-") as directory:
        root = Path(directory)
        records = SQLiteRecordRepository(root / "records.sqlite")
        projects_path = root / "projects.sqlite"
        projects = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(projects_path, standard_registry=registry))
        runtime = StandardRuntime(catalog, records, registry=registry)
        standard_id, version = CARBON_MATERIAL_IDENTITY
        adapter = runtime.excel(standard_id, version)
        workbook = load_workbook(BytesIO(adapter.templates.read_bytes()))
        path = root / "蒸汽案例.xlsx"
        old_power_path = root / "无来源购电.xlsx"
        try:
            for cell, value in {"B3": "过热蒸汽", "C3": 1, "D3": 0.0035, "E3": 26.85,
                                "G3": 0.143, "H3": "自动物性", "I3": "实测值", "J3": "边界外",
                                "L3": "离线启动探针的合成实测输入"}.items():
                workbook["B.9"][cell] = value
            workbook.save(path)
            for cell, value in {"A3": "购入", "B3": "电网电力", "C3": 10, "D3": Decimal("0.5306")}.items():
                workbook["B.8"][cell] = value
            workbook.save(old_power_path)
        finally:
            workbook.close()
        context = adapter.context(period=AccountingPeriod(PeriodType.ANNUAL, date(2026, 1, 1), date(2026, 12, 31)),
                                  enterprise_name="蒸汽核算验证企业", boundary_confirmed=True)
        unconfirmed, = adapter.import_preview(old_power_path, context).units
        if (unconfirmed.can_calculate or records.list_all()
                or not any(problem.code == "EXB01_ELECTRICITY_SOURCE_RECONFIRM" for problem in unconfirmed.errors)):
            raise RuntimeError(f"独立包未拦截无依据的旧购电因子：{unconfirmed.errors}")
        preview = adapter.import_preview(path, context)
        unit, = preview.units
        if not unit.can_calculate or records.list_all():
            raise RuntimeError(f"独立包 Excel 蒸汽预览失败：{unit.errors}")
        project = projects.new_workspace("蒸汽验证项目", standard_id=standard_id, standard_version=version)
        projects.save(replace(project, units=(replace(project.units[0], canonical_input=unit.input_value),)))
        path.unlink()
        saved = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(
            projects_path, standard_registry=registry,
        )).get(project.project_id)
        _, formal, _ = runtime.services(standard_id, version)
        outcome = formal.calculate(saved.units[0].canonical_input)
        if not outcome.successful:
            raise RuntimeError(f"独立包正式核算失败：{outcome.problems}")
        reopened = SQLiteRecordRepository(root / "records.sqlite")
        record, = reopened.list_all()
        report = render_report_docx(build_saved_record_report(reopened, record, standard_registry=registry))
        with ZipFile(BytesIO(report)) as archive:
            xml = archive.read("word/document.xml").decode("utf-8")
        national_asset = files("packages.standards").joinpath(ASSET_NAME).read_bytes()
        return {"standard_id": record.standard_id, "catalog_count": len(catalog.search_standards()),
                "total": str(record.calculation_result.total_amount),
                "unit": record.calculation_result.total_unit, "word_has_if97": "IF97" in xml,
                "unconfirmed_power_blocked": True,
                "national_catalog_checks": national_catalog_checks,
                "national_factors_sha256": sha256(national_asset).hexdigest()}
