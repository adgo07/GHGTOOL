from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING

from openpyxl import load_workbook

from packages.excel.templates import ExcelTemplateService

if TYPE_CHECKING:
    from packages.ui.excel_import_page import ExcelImportPage


def set_annual_import_context(page: "ExcelImportPage", year: int, enterprise_name: str) -> None:
    page.import_enterprise_name.setText(enterprise_name)
    page.import_period_type.setCurrentIndex(page.import_period_type.findData("ANNUAL"))
    page.import_period_start.setText(f"{year}-01-01")
    page.import_period_end.setText(f"{year}-12-31")
    page.import_boundary_confirmed.setChecked(True)


def write_natural_gas_workbook(destination: Path, *, template_bytes: bytes | None = None) -> Path:
    if template_bytes is None:
        template_bytes = ExcelTemplateService.default().read_bytes()
    workbook = load_workbook(BytesIO(template_bytes))
    try:
        fuel = workbook["B.2"]
        fuel["A14"] = "天然气"
        fuel["B14"] = 1.25
        fuel["C14"] = "10⁴Nm³"
        fuel["E14"] = "计算值"
        for cell in ("G14", "J14", "N14"):
            fuel[cell] = "缺省值"
        workbook.save(destination)
    finally:
        workbook.close()
    return destination
