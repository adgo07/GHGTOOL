"""The annual Word brief consumes frozen business results, including non-additive disclosures."""
from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from docx import Document
from openpyxl import load_workbook
from packages.application.enterprise_accounting import COMMON_FIELDS, INDUSTRIES, EnterpriseCalculator, EnterpriseInput, enterprise_report, industry_module
from packages.application.enterprise_workbook import (
    LEGACY_ENTERPRISE_TEMPLATE, read_enterprise_template, template_tables, write_enterprise_template,
)
from packages.application.reporting.annual_sources import parameter_rows
from packages.application.reporting.annual_format import arrange_annual_report, report_formats
from packages.application.reporting.types import ReportSection
from packages.core.models import ParameterSelectionMethod
from packages.infrastructure.reporting.word_renderer import render_report_docx
from tests.annual_source_fixture import reviewed_test_input, isolated_source_bindings


def checked_result(standard, header, tables):
    case = {"header": {"year": "2026", "scope_confirmed": True, **header}, "tables": tables}
    reviewed, bindings = reviewed_test_input(standard, case, industry_module(standard).FORM_SPEC)
    value = EnterpriseInput.make(standard, "test.1", reviewed["header"], reviewed["tables"])
    with isolated_source_bindings(bindings):
        return EnterpriseCalculator(standard).calculate(value, calculated_at=datetime(2026, 11, 25, tzinfo=timezone.utc))


def frozen_report(standard, header, tables):
    now=datetime(2026,11,25,tzinfo=timezone.utc)
    result=checked_result(standard, header, tables)
    assert result.successful, result.problems
    evidence=result.evidence
    record=SimpleNamespace(standard_id=standard,standard_version=evidence.standard_version,
                           input_snapshot=evidence.input_snapshot,calculation_result=result.result,record_id="test.1",
                           created_at=now,problems=result.problems)
    model=enterprise_report(record,*[json.loads(getattr(evidence,name)) for name in (
        "raw_input_snapshot_json","trace_snapshot_json","provenance_snapshot_json","reporting_snapshot_json","report_qualification_json")])
    document=Document(BytesIO(render_report_docx(model)))
    rows=[[cell.text for cell in row.cells] for table in document.tables for row in table.rows]
    return result,rows


class FrozenIndustryBriefTests(unittest.TestCase):
    def test_generated_source_positions_and_zero_annual_fuel_use_the_saved_method(self):
        common = {"label": "燃料甲", "ncv": "22", "carbon_per_gj": ".025", "oxidation_pct": "98"}
        cases = (
            ("gbt_32151_1_2015", {"annual_solid": [common | {"fuel_kind": "燃煤", "quantity": 0, "source_note": "燃料台账 A-7"}]}, 1),
            ("gbt_32151_8_2023", {"fuel_solid": [common | {"quantity": "3", "source_note": source}
                                                 for source in ("活动台账甲", "活动台账乙")]}, 2),
        )
        for standard, tables, row_count in cases:
            with self.subTest(standard=standard):
                result = checked_result(standard, {}, tables)
                self.assertTrue(result.successful, result.problems)
                evidence = result.evidence
                raw, trace, provenance, reporting, qualification = [
                    json.loads(getattr(evidence, name)) for name in (
                        "raw_input_snapshot_json", "trace_snapshot_json", "provenance_snapshot_json",
                        "reporting_snapshot_json", "report_qualification_json",
                    )
                ]
                rows, missing = parameter_rows(raw, trace, provenance, standard_id=standard)
                carbon = [row for row in rows if "单位热值含碳量" in row.label]
                self.assertEqual(len(carbon), row_count)
                self.assertTrue(all("合成证据" in row.source for row in carbon))
                self.assertFalse(any("单位热值含碳量" in label for label in missing))
                if standard == "gbt_32151_1_2015":
                    record = SimpleNamespace(
                        standard_id=standard, standard_version=evidence.standard_version,
                        input_snapshot=evidence.input_snapshot, calculation_result=result.result,
                        record_id="test.fuel", created_at=datetime(2026, 11, 25, tzinfo=timezone.utc),
                        problems=result.problems,
                    )
                    model = enterprise_report(record, raw, trace, provenance, reporting, qualification)
                    annex = next(section for section in model.sections if section.section_id == "power-annex-a")
                    self.assertTrue(any("0 × 22" in note for note in annex.notes))
                    self.assertFalse(any("逐月" in note for note in annex.notes))

    def test_historical_annual_word_uses_frozen_total_when_supporting_snapshots_are_absent(self):
        for standard in ("gbt_32151_1_2015", "gbt_32151_2_2015", "gbt_32151_8_2023"):
            with self.subTest(standard=standard):
                now = datetime(2026, 12, 1, tzinfo=timezone.utc)
                record = SimpleNamespace(
                    standard_id=standard, standard_version=standard.rsplit("_", 1)[-1], record_id="old-record",
                    created_at=now, problems=(),
                    input_snapshot=SimpleNamespace(enterprise_name="历史主体", period=SimpleNamespace(start=now)),
                    calculation_result=SimpleNamespace(total_amount=Decimal("9.75"), total_unit="tCO₂"),
                )
                model = enterprise_report(record, {}, {}, {}, {"input_layout": {"headers": [], "tables": []}}, {})
                word = Document(BytesIO(render_report_docx(model)))
                self.assertTrue(any("9.75" in cell.text for table in word.tables
                                    for row in table.rows for cell in row.cells))
                self.assertTrue(any("以下资料当时未完整记录：分项核算、参数来源、原始填报" in p.text for p in word.paragraphs))
                self.assertFalse(any("待补充的报告附表" in p.text for p in word.paragraphs))
                if standard == "gbt_32151_2_2015":
                    raw = {"adopted_input": {"sf6_events": [], "on_grid_mwh": "40", "imports_mwh": "10",
                                             "exports_mwh": "15", "sales_mwh": "30"}}
                    trace = {"trace": {"loss_mwh": "5", "released_sf6_kg": "0"}, "lines": [
                        {"key": "grid_loss", "label": "网损", "amount": "9.75", "unit": "tCO₂e"},
                        {"key": "sf6", "label": "六氟化硫", "amount": "0", "unit": "tCO₂e"},
                    ]}
                    partial = enterprise_report(record, raw, trace, {}, {}, {})
                    self.assertTrue(any("参数来源" in notice for notice in partial.notices))
                    self.assertFalse(any(section.section_id == "grid-annex-a" for section in partial.sections))

    def test_every_annual_edition_has_source_and_displays_unavailable_annexes(self):
        profiles = report_formats()
        self.assertEqual(set(INDUSTRIES), set(profiles))
        for standard, profile in profiles.items():
            with self.subTest(standard=standard):
                self.assertRegex(profile["pdf_sha256"], r"^[0-9a-f]{64}$")
                first, last = profile["pdf_pages"]
                self.assertGreaterEqual(first, 1)
                self.assertGreaterEqual(last, first)
                self.assertGreater(len(profile["tables"]), 0)
                self.assertEqual(len(profile["tables"]), len(set(profile["tables"])))
                sections = arrange_annual_report(standard, (ReportSection("enterprise", "", ()),), (), {})
                missing = next(section for section in sections if section.section_id == "pending-annexes")
                self.assertIn(f"附录 {profile['appendix']}", missing.notes[0])
                self.assertIn(", ".join(profile["tables"]), missing.notes[0])

    def test_factor_display_preserves_small_nonzero_value_and_integral_gwp(self):
        from packages.application.reporting.industry_display import display_parameter

        self.assertEqual(display_parameter("0.1234567", "电力排放因子", "tCO₂/MWh"), "0.1235")
        self.assertEqual(display_parameter("0.00000356", "热力排放因子", "tCO₂/GJ"), "3.560E-6")
        self.assertEqual(display_parameter("23500.00", "六氟化硫 GWP", ""), "23500")

    def test_word_groups_emission_amounts_and_keeps_year_gwp_and_original_values(self):
        from packages.application.reporting.types import ReportCell, ReportModel, ReportRow, ReportTable

        values = ("86400", "2026", "23500", "86400.000")
        table = ReportTable(
            "format", "核算结果", ("排放量（tCO₂）", "报告年度", "GWP₁₀₀", "原始填报值"),
            (ReportRow(tuple(ReportCell(value) for value in values)),),
        )
        report = ReportModel("1", "record.format", "核算报告（编制稿）", "2024", "2026 年",
                             "2026-12-30", (), (ReportSection("annual", "排放结果", (table,)),), ())
        word = Document(BytesIO(render_report_docx(report)))
        self.assertEqual(
            tuple(cell.text for cell in word.tables[0].rows[1].cells),
            ("86,400", "2026", "23500", "86400.000"),
        )

    def test_frozen_parameter_source_does_not_use_position_or_pick_an_ambiguous_row(self):
        submitted = {"quantity": "3.0", "factor": ".50", "factor_factor_basis": "实测凭证 A-1"}
        raw = {
            "tables": {"fuel": [{}, submitted]},
            "adopted_input": {"tables": {"fuel": [{"id": "fuel-1", "quantity": "3", "factor": "0.5"}]}},
        }
        parameter = {"line_id": "fuel-1", "key": "factor", "label": "采用因子", "unit": "tCO₂/t", "value": "0.5"}
        provenance = {"parameters": [parameter]}
        rows, missing = parameter_rows(raw, {}, provenance)
        self.assertEqual(rows[0].source, "实测凭证 A-1")
        self.assertEqual(missing, ())
        raw["tables"]["fuel"].append(submitted | {"factor_factor_basis": "另一条凭证"})
        rows, missing = parameter_rows(raw, {}, provenance)
        self.assertEqual(rows[0].source, "")
        self.assertEqual(missing, ("采用因子",))

    def test_cement_report_keeps_activity_and_factor_evidence_separate(self):
        standard = "gbt_32151_8_2023"
        result = checked_result(standard, {}, {
            "fuel_solid": [{"label": "燃料甲", "quantity": "3", "ncv": "22",
                            "carbon_per_gj": ".025", "oxidation_pct": "98", "source_note": "燃料台账 A-7"}],
            "bought_power": [{"label": "厂区电力", "quantity": "6", "factor": ".5", "source_note": "购电发票 A-8"}],
            "sold_power": [{"label": "厂区电力", "quantity": "2", "factor": ".5", "source_note": "输出台账 A-9"}],
        })
        self.assertTrue(result.successful, result.problems)
        evidence = result.evidence
        record = SimpleNamespace(
            standard_id=standard, standard_version=evidence.standard_version, input_snapshot=evidence.input_snapshot,
            calculation_result=result.result, record_id="test.report", created_at=datetime(2026, 11, 25, tzinfo=timezone.utc),
            problems=result.problems,
        )
        model = enterprise_report(record, *[json.loads(getattr(evidence, name)) for name in (
            "raw_input_snapshot_json", "trace_snapshot_json", "provenance_snapshot_json",
            "reporting_snapshot_json", "report_qualification_json",
        )], supplementary_info={"permit_number": "示例许可 1"})
        document = Document(BytesIO(render_report_docx(model)))
        paragraphs = "\n".join(paragraph.text for paragraph in document.paragraphs)
        self.assertIn("2026-01-01 至 2026-12-31", paragraphs)
        self.assertIn("报告主体（盖章）", paragraphs)
        self.assertIn("法定代表人或授权代表签字", paragraphs)
        self.assertIn("核算结论", paragraphs)
        self.assertIn("尚缺表 B.2, B.3", paragraphs)
        rows = [[cell.text for cell in row.cells] for table in document.tables for row in table.rows]
        self.assertIn(["排污许可证编号", "示例许可 1"], rows)
        self.assertTrue(any(row[-1] == "燃料台账 A-7" for row in rows))
        parameter_rows = [row for row in rows if len(row) == 4 and row[1] == "单位热值含碳量"]
        self.assertEqual(1, len(parameter_rows))
        self.assertIn("燃料甲", parameter_rows[0][0])
        self.assertIn("合成证据", parameter_rows[0][-1])
        self.assertNotIn("燃料台账 A-7", parameter_rows[0][-1])
        self.assertTrue(any(row[0].startswith("购入 ·") and Decimal(row[-1]) == 3 for row in rows))
        self.assertTrue(any(row[0].startswith("输出 ·") and Decimal(row[-1]) == -1 for row in rows))

    def test_existing_cement_stamping_and_sulfuric_acid_workbooks_remain_readable(self):
        cases = ("gbt_32151_8_2023", "gbt_32151_51_2025", "gbt_32151_54_2025")
        for standard in cases:
            with self.subTest(standard=standard), TemporaryDirectory() as folder:
                spec = industry_module(standard).FORM_SPEC
                path = Path(folder) / "既有年度模板.xlsx"
                write_enterprise_template(path, standard, spec)
                book = load_workbook(path)
                try:
                    book["_template"]["A1"] = LEGACY_ENTERPRISE_TEMPLATE
                    for index, (field, _, _) in enumerate((*COMMON_FIELDS, *spec["headers"]), 2):
                        value = {"year": "2026", "scope_confirmed": "是"}.get(field)
                        if value is not None:
                            book["企业信息"].cell(index, 2, value)
                    for key, title, _, fields in template_tables(spec):
                        if key in spec["legacy_omitted_tables"]:
                            del book[title]
                            continue
                        sheet = book[title]
                        if sheet.max_column > len(fields):
                            sheet.delete_cols(len(fields) + 1, sheet.max_column - len(fields))
                        if key in ("bought_power", "power_in"):
                            values = {"quantity": "6", "amount": "6", "factor": ".5"}
                            book[title].append([values.get(field) for field, _, _ in fields])
                            for column, (field, _, _) in enumerate(fields, 1):
                                if field == "power_category":
                                    book[title].delete_cols(column)
                                    break
                    book.save(path)
                finally:
                    book.close()
                header, tables = read_enterprise_template(path, standard, spec)
                case = EnterpriseInput.make(standard, "old.template", header, tables)
                old_result = EnterpriseCalculator(standard).calculate(case)
                self.assertTrue(old_result.blocked)
                self.assertIn("取值依据", old_result.problems[0].message)
                reviewed = checked_result(standard, header, tables)
                self.assertEqual(reviewed.result.total_amount, Decimal("3"))

    def test_stamping_and_sulfuric_acid_require_zero_for_declared_eligible_purchases(self):
        cases = (
            ("gbt_32151_51_2025", "符合条件的市场化非化石购电", {"value": "4"}),
            ("gbt_32151_54_2025", "购入电量采用适用绿证", {"value": "4", "description": "已核对结算电量"}),
        )
        for standard, category, disclosure in cases:
            with self.subTest(standard=standard):
                ordinary = {"amount": "6", "factor": ".5", "power_category": "常规网电"}
                qualified = {"amount": "4", "factor": "0", "power_category": category}
                tables = {"power_in": [ordinary, qualified], "disclosure_green_power": [disclosure]}
                result, _ = frozen_report(standard, {}, tables)
                self.assertEqual(result.result.total_amount, Decimal("3"))
                self.assertTrue(any(item.value_used == 0 and item.unit_used == "tCO₂/MWh"
                                    for item in result.parameter_snapshots))
                for mixed, message in (
                    ([ordinary, qualified | {"factor": ".5"}], "零因子"),
                    ([ordinary | {"factor": "0"}], "常规网电"),
                    ([qualified | {"power_category": "自产自用"}], "自产自用电量无需作为购入"),
                ):
                    blocked = checked_result(standard, {}, tables | {"power_in": mixed})
                    self.assertFalse(blocked.successful)
                    self.assertIn(message, str(blocked.problems))
                missing_category, _ = frozen_report(standard, {}, tables | {"power_in": [ordinary]})
                self.assertEqual(missing_category.result.total_amount, Decimal("3"))
                self.assertTrue(any("请核对" in str(problem) for problem in missing_category.problems))

    def test_cement_alternative_fuels_are_frozen_and_reported_separately(self):
        standard = "gbt_32151_8_2023"
        result, rows = frozen_report(standard, {"alternative_fuel_note": "交接备注"}, {
            "bought_power": [{"quantity": "4", "factor": ".5"}],
            "alternative_fuel_heat": [{"material_name": "旧轮胎", "quantity": "2", "ncv": "8",
                                       "factor": ".5", "non_biogenic_pct": "25", "source_note": "化验记录 RH-1"}],
            "alternative_fuel_mass": [
                {"material_name": "协同处理甲", "production_line": "一线", "quantity": "4",
                 "factor": "1", "non_biogenic_pct": "25"},
                {"material_name": "污泥乙", "quantity": "6", "factor": "2", "non_biogenic_pct": "0"},
            ],
        })
        self.assertEqual(result.result.total_amount, Decimal("2"))
        for label, value in (("替代燃料和协同处置废弃物燃烧排放合计", "3"),
                             ("旧轮胎", "2"), ("一线 · 协同处理甲", "1"), ("污泥乙", "0")):
            self.assertTrue(any(row[0] == label and Decimal(row[1]) == Decimal(value) for row in rows), rows)
        self.assertTrue(any(row[0] == "1" and row[2:3] == ["化验记录 RH-1"] for row in rows))
        self.assertTrue(any("RH-1" in cell for row in rows for cell in row))
        self.assertTrue(any("E.1" in cell for row in rows for cell in row))
        self.assertTrue(any("交接备注" in row for row in rows))
        self.assertEqual(result.evidence.effective_rule_ids[-3:], (
            "alternative_fuel_heat", "alternative_fuel_mass", "GHG-POL-NCSC-001",
        ))

    def test_chemical_units_and_green_power_visible_but_not_counted_twice(self):
        result,rows=frozen_report("gbt_32151_10_2023",{"nitric_activity":"否"},{
            "power_in":[dict(unit_id="车间甲",amount=10,factor=".3",source_note="laboratory"),
                        dict(unit_id="车间乙",amount=20,factor=".2")],
            "green_power":[dict(kind="外购",amount=12)],})
        self.assertEqual(result.result.total_amount,7)
        for label,value in (("车间甲",3),("车间乙",4),("外购绿电",12)):
            self.assertTrue(any(row[0]==label and Decimal(row[1])==value for row in rows),rows)
        self.assertTrue(any("laboratory" in cell for row in rows for cell in row))

    def test_unit_summary_uses_unit_frozen_with_the_record(self):
        standard = "gbt_32151_15_2023"
        now = datetime(2026, 11, 25, tzinfo=timezone.utc)
        record = SimpleNamespace(
            standard_id=standard, standard_version="2023", created_at=now, record_id="refinery.sample", problems=(),
            input_snapshot=SimpleNamespace(enterprise_name="化工厂区", period=SimpleNamespace(start=now)),
            calculation_result=SimpleNamespace(total_amount=Decimal("3"), total_unit="tCO₂"),
        )
        trace = {"lines": [], "unit_totals": {"厂区甲": "1", "厂区乙": "2"}}
        report = enterprise_report(record, {}, trace, {"parameters": []}, {}, {})
        table = next(table for section in report.sections for table in section.tables if table.table_id == "units")
        self.assertEqual([row.cells[-1].value for row in table.rows], ["tCO₂", "tCO₂"])

    def test_coal_appendix_d_market_only_is_visible_alongside_mine_post_activity(self):
        result,rows=frozen_report("gbt_32151_11_2026",{"noncontinuous_annual":"否"},{
            "nonfossil_power":[dict(flow_id="交易甲",route="市场交易单列",amount=5,factor=".2",inclusion="仅单列")],
            "mines":[dict(mine_id="矿甲",kind="露天",method="产量因子",coal=10000,ch4_factor=1,post_activity="有",post_factor=".2")],})
        self.assertEqual(result.result.total_amount,Decimal("240.912"))
        self.assertTrue(any("市场交易单列" in row[0] and "仅单列" in row[0] and Decimal(row[1])==1 for row in rows))
        self.assertTrue(any("矿甲" in row[0] and "矿后甲烷" in row[0] and Decimal(row[1])==Decimal(".2") for row in rows))
        self.assertTrue(any(s.selection_method==ParameterSelectionMethod.SYSTEM_RECOMMENDED and s.unit_used=="tCO₂e/tCH₄"
                            for s in result.parameter_snapshots))
        self.assertTrue(any("6.2.3.1" in cell and "GB/T 32151.11" in cell for row in rows for cell in row))
