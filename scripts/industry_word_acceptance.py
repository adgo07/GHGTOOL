"""Generate one Excel-origin formal Record and Word export for every local industry edition."""
from __future__ import annotations

import argparse
from datetime import date
from decimal import Decimal, ROUND_HALF_UP, localcontext
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from docx import Document
from PySide6.QtWidgets import QApplication, QWidget
from packages.application.enterprise_accounting import EnterpriseCalculator, EnterpriseInput, industry_module
from packages.application.enterprise_registry import INDUSTRIES
from packages.excel.enterprise_workbook import read_enterprise_template, template_tables
from packages.application.formal_accounting import FormalAccountingUseCase
from packages.application.reporting.industry_display import display_amount
from packages.persistence import SQLiteCatalogRepository, SQLiteRecordRepository, SQLiteSettingsRepository, build_catalog_database
from packages.reference_data import DEFAULT_SOURCE_PATH
from packages.standards.industry_factor_policy import annual_factor_form
from packages.ui.export_location import ExportLocationService
from packages.ui.report_export import export_saved_record_report
from scripts import build_industry_examples as examples
from scripts import rpt02_acceptance_samples as carbon


def carbon_case(workbook, catalog, repository):
    source = workbook.with_name(workbook.stem + " 原始资料.md")
    source.write_text("# 模拟天然气计量与检测记录\n\n|凭证|原始值|单位|录入单元格|\n|---|---:|---|---|\n"
                      "|本期天然气计量单 GAS-01|1.25|万 Nm³|B.2!B14|\n"
                      "|天然气含碳量检测单 GAS-C01|0.5|tC/万 Nm³|B.2!D14|\n"
                      "|燃烧氧化率检测单 GAS-O01|98|%|B.2!I14|\n", encoding="utf-8")
    templates = carbon.ExcelTemplateService.default()
    carbon._write_appendix_b_input(workbook, templates)
    calc = carbon.CarbonMaterialCalculator(parameter_resolver=carbon.create_g06_parameter_resolver(catalog))
    importer = carbon.AppendixBWorkbookImporter(preview_use_case=carbon.CarbonAccountingPreviewUseCase(calc),
        catalog_service=carbon.CatalogQueryService(catalog), template_service=templates)
    preview = importer.import_preview(workbook, context=carbon.AppendixBImportContext(period=carbon._SAMPLE_PERIOD,
                                      boundary_confirmed=True, enterprise_name="模拟炭素材料生产企业"))
    unit, = [u for u in preview.units if u.can_calculate]
    record = carbon._formal_record(carbon.CarbonAccountingUseCase(calc, repository), unit.input_value,
                                   ingress_provenance=carbon._appendix_b_ingress_provenance(preview, unit, workbook))
    # Independently evaluate the synthetic gas record at the declared 40-digit precision.
    with localcontext() as context:
        context.prec = 40
        context.rounding = ROUND_HALF_UP
        expected = Decimal("1.25") * Decimal("0.5") * Decimal("0.98") * (Decimal(44) / 12)
    if record.calculation_result.total_amount != expected:
        raise ValueError("天然气实测体积含碳量算例未与独立算式一致。")
    return record, expected, f"见《{source.name}》。模拟燃料计量台账 B.2!B14；模拟含碳量检测单 B.2!D14；模拟氧化率检测单 B.2!I14。"


def write_mock_sources(workbook, spec, case):
    """Write the synthetic source values before filling any cells of the import workbook."""
    from packages.application.enterprise_accounting import COMMON_FIELDS

    def cell(value):
        return str(value).replace("|", "｜").replace("\n", " / ")

    destination = workbook.with_name(workbook.stem + " 原始资料.md")
    content = [f"# {workbook.stem} 模拟企业原始资料", "", "本底稿由验收算例生成。原始填报值按企业提供资料留存；采用的标准系数和外部发布因子在报告中另列其依据。", ""]
    citations = [f"企业信息来自《{destination.name}》的主体登记栏，录入《{workbook.name}》企业信息页。"]
    for group, fields, rows in [("主体登记", (*COMMON_FIELDS, *spec["headers"]), [case["header"]]),
                                 *((title, fields, case["tables"].get(key, ()))
                                   for key, title, _, fields in template_tables(spec))]:
        if not rows:
            continue
        content += [f"## {group}", "", "|记录|数据项|原始值|单位|资料说明|", "|---|---|---|---|---|"]
        for index, row in enumerate(rows, 1):
            for key, label, unit in fields:
                value = row.get(key)
                if value in (None, ""):
                    continue
                note = row.get(key + "_factor_basis") or row.get("source_note") or "该模拟台账本行"
                content.append(f"|{index}|{cell(label)}|{cell(value)}|{cell(unit)}|{cell(note)}|")
        content.append("")
        if group != "主体登记":
            citations.append(f"{group}：见《{destination.name}》“{group}”记录 1 至 {len(rows)}；"
                             f"对应《{workbook.name}》同名工作表第 3 至 {len(rows)+2} 行。")
    destination.write_text("\n".join(content), encoding="utf-8")
    return "\n".join(citations)


def annual_case(sid, case, review, workbook, catalog, repository):
    selected, missing, _ = examples._example_case(sid, case, review)
    if missing:
        raise ValueError(f"{sid} 缺少可正式核算的有据样例")
    spec = industry_module(sid).FORM_SPEC
    citations = write_mock_sources(workbook, annual_factor_form(sid, spec), selected)
    examples.fill_and_verify(workbook, sid, selected)
    header, tables = read_enterprise_template(workbook, sid, spec)
    value = EnterpriseInput.make(sid, "audit.sample", header, tables)
    calculator = EnterpriseCalculator(sid, carbon.CatalogQueryService(catalog).standard_implementation_date(sid))
    outcome = FormalAccountingUseCase(calculator, repository).calculate(value)
    expected = Decimal(selected["expected"])
    if not outcome.successful or outcome.result.total_amount != expected:
        raise ValueError(f"{sid} 正式核算与独立预期 {expected} 不符：{outcome.problems}")
    return outcome.record, expected, citations


def generate(destination, parts=None):
    destination.mkdir(parents=True, exist_ok=False)
    inputs, reports, evidence = [destination / label for label in ("填报底表", "导出报告", "工作底稿")]
    for folder in (inputs, reports, evidence):
        folder.mkdir()
    app = QApplication.instance() or QApplication([])
    parent = QWidget()
    repository = SQLiteRecordRepository(evidence / "records.sqlite")
    catalog = SQLiteCatalogRepository(build_catalog_database(DEFAULT_SOURCE_PATH, evidence / "catalog.sqlite"))
    locations = ExportLocationService(SQLiteSettingsRepository(evidence / "settings.sqlite"))
    locations.set_preferred_directory(str(reports))
    cases = {}
    for path in examples.CASES.glob("*_enterprise_forms.json"):
        cases.update(json.loads(path.read_text(encoding="utf-8-sig")))
    reviews = json.loads((examples.CASES / "standalone_factor_acceptance.json").read_text(encoding="utf-8"))
    if set(cases) != set(INDUSTRIES) or set(reviews) != set(cases):
        raise ValueError("算例清单与正式年度行业入口不一致")
    names = {sid: item[0] for sid, item in INDUSTRIES.items()}
    names["gbt_32151_34_2024"] = "炭素材料生产企业"
    if parts:
        names = {sid: name for sid, name in names.items() if int(sid.split("_")[2]) in parts}
        if len(names) != len(set(parts)):
            raise ValueError("所选版次在标准目录中不存在")
    results = []
    for sid in sorted(names, key=lambda s: int(s.split("_")[2])):
        part = int(sid.split("_")[2])
        workbook = inputs / f"{part:02} {names[sid]}.xlsx"
        if part == 34:
            record, expected, citations = carbon_case(workbook, catalog, repository)
        else:
            record, expected, citations = annual_case(sid, cases[sid], reviews[sid], workbook, catalog, repository)
        document = reports / (workbook.stem + ".docx")
        supplementary = dict(enterprise_name=record.input_snapshot.enterprise_name, organization_nature="模拟工业企业",
            industry=names[sid], legal_representative="模拟负责人", preparer_name="模拟编制员",
            contact_person="模拟联系人", prepared_on=date.today().isoformat(),
            activity_evidence_index=citations, supplementary_note="本次报告使用模拟企业数据，仅用于软件验收。")
        if part in (18, 51):
            # Export-only mock registration card. Classification follows the simulated primary product.
            code, product = ("3393", "模锻锻件") if part == 18 else ("3481", "冲压金属密封件")
            card = dict(industry_code=code, products_and_process=product, social_credit_code=f"模拟登记编号-{part}",
                        registered_address=f"模拟产业园 {part} 号", office_address="同注册地址",
                        legal_phone="测试内线 101", legal_fax="未设传真", legal_mail="同注册地址", legal_postcode="750000",
                        supervisor="模拟分管负责人", supervisor_phone="测试内线 102", emissions_department="能源统计科",
                        department_head="模拟科长", department_phone="测试内线 103", department_mobile="模拟专线 103",
                        department_email="head@example.invalid", department_fax="未设传真", phone="测试内线 104",
                        contact_mobile="模拟专线 104", contact_email="carbon@example.invalid", contact_fax="未设传真",
                        contact_mail="同注册地址", contact_postcode="750000", report_boundary="本法人单一厂址，含生产及辅助设施",
                        boundary_changes="与上一年度相同")
            profile_name = f"{part} 模拟主体登记卡.json"
            (inputs / profile_name).write_text(json.dumps(card, ensure_ascii=False, indent=2), encoding="utf-8")
            supplementary.update(card)
            supplementary["activity_evidence_index"] += f"\n主体属性和边界引自《{profile_name}》。"
        with patch("packages.ui.report_export.show_export_success"), patch("packages.ui.report_export.QMessageBox.critical", side_effect=RuntimeError):
            saved = export_saved_record_report(parent, repository, repository.get(record.record_id),
                supplementary_dialog=lambda _: supplementary, file_dialog=lambda *_: (str(document), ""),
                export_location_service=locations)
        digest = sha256(document.read_bytes()).hexdigest()
        if not saved or repository.list_audit(record.record_id)[-1].details["document_sha256"].lower() != digest:
            raise ValueError(f"{sid} 正式 Word 导出与导出留痕不一致")
        word = Document(document)
        results.append(dict(part=part, standard=sid, title=names[sid], workbook=workbook.name, report=document.name,
            record=record.record_id, total=str(record.calculation_result.total_amount), expected=str(expected),
            unit=record.calculation_result.total_unit, tables=len(word.tables), sha256=digest))
        print(sid, record.calculation_result.total_amount, flush=True)
    (evidence / "导出清单.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")


def audit_exported_files(directory, required_tables):
    """Compare DOCX table captions to the independent inventory transcribed from the local PDFs."""
    import re

    manifest = json.loads((directory / "工作底稿/导出清单.json").read_text(encoding="utf-8"))
    requirements = json.loads(required_tables.read_text(encoding="utf-8"))
    rendered = json.loads((directory / "分页核对/wps-render-results.json").read_text(encoding="utf-8-sig"))
    pages = {row["filename"]: row for row in rendered}
    if set(requirements) != {str(row["part"]) for row in manifest} or len(manifest) != len(pages):
        raise ValueError("原件目录、导出清单与分页结果不齐。")
    report = []
    matched = expected = complete = 0
    for entry in manifest:
        file = directory / "导出报告" / entry["report"]
        digest = sha256(file.read_bytes()).hexdigest()
        page = pages[file.name]
        if digest != entry["sha256"] or digest != page["docx_sha256"]:
            raise ValueError(f"{file.name} 与本轮导出或分页使用的文件不一致")
        if Decimal(entry["total"]) != Decimal(entry["expected"]):
            raise ValueError(f"{file.name} 与独立算例总量不一致")
        numbers = set()
        for paragraph in Document(file).paragraphs:
            number = re.match(r"^表\s*([A-Z]\s*[.．]\s*\d+|\d+)\b", paragraph.text.strip())
            if number:
                caption = re.sub(r"\s+", "", number[1]).replace("．", ".")
                if caption in numbers:
                    raise ValueError(f"{file.name} 重复列出表 {caption}")
                numbers.add(caption)
        tables = requirements[str(entry["part"])]
        missing = [number for number in tables if number not in numbers]
        found = len(tables) - len(missing)
        matched += found
        expected += len(tables)
        complete += not missing
        std = f"GB/T 32151.{entry['part']}—{entry['standard'].split('_')[-1]}"
        report.append(f"|{std} {entry['title']}|[Word](<导出报告/{file.name}>)|{entry['total']} {entry['unit']}|"
                      f"{page['pages']}|{found}/{len(tables)}|{', '.join(missing) or '表号齐全，须逐栏核对'}|")
    title = ["# 逐行业 Word 验收台账", "",
             f"核对 {len(manifest)} 份 Word 的导出指纹、WPS 分页及正式核算预期。原件要求的附表编号共 {expected} 个，"
             f"本轮检出 {matched} 个，{complete} 份报告的编号齐全。逐栏数据来源、计算和版式合规须另行核验。", "",
             "|版次与主体|样本|正式结果|页数|已见 / 应有附表|缺少的原件附表|", "|---|---|---:|---:|---:|---|"]
    (directory / "逐行业验收台账.md").write_text("\n".join(title + report) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--part", type=int, action="append", help="仅从正式入口重新填报指定版次，可重复指定")
    parser.add_argument("--audit-table-index", type=Path, help="按本地原件整理的附表编号 JSON，核对已有的导出与 WPS 分页结果")
    args = parser.parse_args()
    if args.audit_table_index:
        audit_exported_files(args.output.resolve(), args.audit_table_index)
    else:
        generate(args.output.resolve(), args.part)
