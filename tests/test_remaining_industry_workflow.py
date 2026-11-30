"""All added editions through the released workbook, project, record and Word entry points."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from openpyxl import load_workbook

from packages.application.catalog_queries import CatalogQueryService
from packages.application.enterprise_accounting import COMMON_FIELDS, EnterpriseInput, industry_module
from packages.application.enterprise_workbook import read_enterprise_template, template_tables, write_enterprise_template
from packages.application.industry_review import formulas_for
from packages.application.project_workspaces import AccountingUnitType, AccountingUnitWorkspace, ProjectWorkspace
from packages.application.reporting.service import build_saved_record_report
from packages.application.standard_registry import StandardRuntime
from packages.infrastructure.reporting.word_renderer import render_report_docx
from packages.persistence import SQLiteRecordRepository
from packages.persistence.projects_repository import SQLiteProjectWorkspaceRepository
from packages.standards.industry_factor_policy import annual_factor_form
from packages.standards.remaining_industries import REMAINING_TITLES
from tests.annual_source_fixture import reviewed_test_input, isolated_source_bindings
from tests.test_remaining_annual_boundaries import boundary_example, required_boundary_data


class RemainingIndustryWorkflowTests(unittest.TestCase):
    def test_all_34_workbooks_reopen_and_produce_independent_official_records(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            records = SQLiteRecordRepository(root / "records.sqlite")
            projects = SQLiteProjectWorkspaceRepository(root / "projects.sqlite")
            runtime = StandardRuntime(CatalogQueryService.empty(), record_repository=records)
            for index, (standard, name) in enumerate(REMAINING_TITLES.items()):
                with self.subTest(edition=standard):
                    existing_record_count = len(records.list_all())
                    _, formal, preview = runtime.services(standard)
                    self.assertTrue(formulas_for(standard))
                    definition = industry_module(standard)
                    spec = definition.FORM_SPEC
                    path = root / f"{name} 企业模板.xlsx"
                    write_enterprise_template(path, standard, spec)
                    values, expected = boundary_example(int(standard.split("_")[2]))
                    book = load_workbook(path)
                    source_spec = annual_factor_form(standard, spec)
                    try:
                        info, activity_tables = required_boundary_data(standard, values)
                        info.update(enterprise_name="合成企业", scope_confirmed="是")
                        sample, bindings = reviewed_test_input(standard, {"header": info, "tables": activity_tables}, spec)
                        info, activity_tables = sample["header"], sample["tables"]
                        for n, (field, _, _) in enumerate((*COMMON_FIELDS, *source_spec["headers"]), 2):
                            if field in info:
                                book["企业信息"].cell(n, 2, info[field])
                        for key, sheet, _, fields in template_tables(source_spec):
                            for row in activity_tables.get(key, ()):
                                book[sheet].append([row.get(field) for field, _, _ in fields])
                        book.save(path)
                    finally:
                        book.close()
                    header, tables = read_enterprise_template(path, standard, spec)
                    input_id = f"unit.{index}"
                    original = EnterpriseInput.make(standard, input_id, header, tables)
                    with isolated_source_bindings(bindings):
                        preview_result = preview.calculate(original)
                    self.assertTrue(preview_result.successful, preview_result.problems)
                    self.assertEqual(preview_result.result.total_amount, expected)
                    self.assertEqual(len(records.list_all()), existing_record_count)

                    unit = AccountingUnitWorkspace(input_id, name, AccountingUnitType.WHOLE_SITE, 0, {},
                                                  canonical_input=original)
                    project = ProjectWorkspace(f"project.{index}", name, input_id, (unit,), standard, definition.version)
                    projects.save(project)
                    path.unlink()
                    saved = SQLiteProjectWorkspaceRepository(root / "projects.sqlite").get(project.project_id)
                    restored = saved.units[0].canonical_input
                    self.assertEqual(restored, original)
                    with isolated_source_bindings(bindings):
                        outcome = formal.calculate(restored)
                    self.assertTrue(outcome.successful, outcome.problems)
                    record = records.get(outcome.record.record_id)
                    self.assertEqual(record.standard_id, standard)
                    self.assertEqual(record.calculation_result.total_amount, expected)
                    report = build_saved_record_report(records, record)
                    with ZipFile(BytesIO(render_report_docx(report))) as doc:
                        content = doc.read("word/document.xml").decode()
                        self.assertIn(name, content)
                        self.assertIn(str(expected), content)
            self.assertEqual(len(records.list_all()), len(REMAINING_TITLES))
