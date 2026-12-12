"""Annual account source review at the desktop and Excel canonical entry points."""

import json
from datetime import date, datetime, timezone
from decimal import Decimal, localcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from openpyxl import load_workbook

from packages.application.enterprise_accounting import EnterpriseCalculator, EnterpriseCodec, EnterpriseInput, industry_module
from packages.application.enterprise_workbook import (
    COMMON_FIELDS, EXTENDED_ENTERPRISE_TEMPLATE, LEGACY_ENTERPRISE_TEMPLATE, SOURCE_AWARE_ENTERPRISE_TEMPLATE,
    EnterpriseWorkbookAdapter, read_enterprise_template, template_tables, write_enterprise_template,
)
from packages.application.formal_accounting import FormalAccountingUseCase
from packages.application.industry_review import formulas_for
from packages.application.industry_workbook import read_industry_workbook, write_industry_template
from packages.persistence import InMemoryRecordRepository
from packages.standards.industry_electricity_scope import (
    DIRECT_NONFOSSIL_POWER, GEOGRAPHIC_POWER, MARKET_POWER, NATIONAL_FALLBACK_POWER, RESIDUAL_POWER,
    PROOF_COLUMN, RESIDUAL_SUBJECT, SCOPE_COLUMNS,
)
from packages.standards.industry_factor_policy import annual_factor_form
from packages.standards.national_default_factors import NationalDefaultFactor, _check_conversion
from tests.national_factor_fixture import load_test_asset


GYPSUM = "gbt_32151_39_2025"
HEADER = {"year": "2026", "scope_confirmed": True}


class NationalAnnualFactors(TestCase):
    def calculate(self, standard, table, row):
        value = EnterpriseInput.make(standard, "test.input", HEADER, {table: [row]})
        return EnterpriseCalculator(standard).calculate(value)

    def test_invalid_factor_names_the_row_and_field_without_parser_details(self):
        for standard, table, source, field in (
            ("gbt_32151_52_2025", "power_in", {"factor_region": "全国", "factor_factor_basis": "国家库"}, "适用排放因子"),
            (GYPSUM, "heat_in", {"factor_factor_basis": "供热方：供热证明"}, "对应排放因子"),
            ("gbt_32151_14_2023", "oxalic_purity", {}, "纯组分分解系数"),
        ):
            for invalid in ("待核实", "NaN", True, 0.6):
                with self.subTest(standard=standard, invalid=invalid):
                    result = self.calculate(standard, table, source | {"factor": invalid})
                    self.assertTrue(result.blocked)
                    message = result.problems[0].message
                    self.assertIn("第 1 行", message)
                    self.assertIn(field, message)
                    self.assertIn("请填写有效的", message)
                    self.assertNotRegex(message, "[a-zA-Z]{4,}")

    def test_grid_loss_uses_the_same_year_supply_factor_from_excel(self):
        standard = "gbt_32151_2_2015"
        annual = annual_factor_form(standard, industry_module(standard).FORM_SPEC)
        calculator = EnterpriseCalculator(standard)
        values = {
            "year": 2022, "enterprise_name": "历史线损验收", "scope_confirmed": "是", "province": "宁夏",
            "on_grid_mwh": 1000, "imports_mwh": 120, "exports_mwh": 70, "sales_mwh": 1010,
            "electricity_factor_factor_basis": "国家库",
        }
        with TemporaryDirectory() as folder:
            path = Path(folder) / "电网线损.xlsx"
            adapter = EnterpriseWorkbookAdapter(standard, calculator)
            adapter.write_template(path)
            book = load_workbook(path)
            for row, (field, _, _) in enumerate((*COMMON_FIELDS, *annual["headers"]), 2):
                if field in values:
                    book["企业信息"].cell(row, 2, values[field])
            book.save(path)
            book.close()
            canonical = adapter.read_input(path, "test.grid.national.excel")
        outcome = calculator.calculate(canonical, calculated_at=datetime.fromisoformat("2025-01-10T00:00:00+08:00"))
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("23.4280"))
        self.assertEqual(outcome.result.total_unit, "tCO₂e")
        self.assertTrue(outcome.result.algorithm_version.endswith("-NCSC2"))

    def test_official_url_cannot_substitute_for_an_adopted_factor(self):
        url = "主管部门：https://www.mee.gov.cn/audit-no-such-source"
        standard = "gbt_32151_2_2015"
        records = InMemoryRecordRepository()
        use_case = FormalAccountingUseCase(EnterpriseCalculator(standard), records)
        header = HEADER | {
            "year": "2022", "province": "宁夏", "on_grid_mwh": "1000", "imports_mwh": "120",
            "exports_mwh": "70", "sales_mwh": "1010",
        }
        for supplied in (
            {"electricity_factor_factor_basis": url}, {"factor_source": url},
        ):
            case = EnterpriseInput.make(standard, "test.grid.unverified", header | {"electricity_factor": ".99"} | supplied, {})
            self.assertTrue(use_case.calculate(case, calculated_at=datetime(2025, 1, 10, tzinfo=timezone.utc)).blocked)
        self.assertEqual(records.list_all(), ())
        for standard, table in (
            ("gbt_32151_1_2015", "purchased_power"), ("gbt_32151_3_2015", "bought_heat"),
            ("gbt_32151_6_2015", "bought_heat"), ("gbt_32151_52_2025", "heat_in"),
            ("gbt_32151_20_2024", "bought_heat"), ("gbt_32151_37_2024", "heat_in"),
        ):
            with self.subTest(standard=standard):
                fields = industry_module(standard).FORM_SPEC["tables"][table][1]
                quantity = next(field for field, _, unit in fields if unit in {"MWh", "GJ"})
                outcome = self.calculate(standard, table, {quantity: "10", "factor": ".99", "factor_factor_basis": url})
                self.assertTrue(outcome.blocked)
                self.assertIn("取值依据", outcome.problems[0].message)

    def test_production_power_factor_from_excel_freezes_publication_and_accounting_dates(self):
        standard = "gbt_32151_52_2025"
        form = industry_module(standard).FORM_SPEC
        annual = annual_factor_form(standard, form)
        calculator = EnterpriseCalculator(standard)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "国家库购电.xlsx"
            adapter = EnterpriseWorkbookAdapter(standard, calculator)
            adapter.write_template(path)
            book = load_workbook(path)
            book["企业信息"]["B2"] = 2026
            book["企业信息"]["B4"] = "是"
            for table, sheet, _, fields in template_tables(annual):
                if table == "power_in":
                    entered = {"amount": 100, "factor_region": "全国", "factor_factor_basis": "国家库"}
                    for index, (field, _, _) in enumerate(fields, 1):
                        if field in entered:
                            book[sheet].cell(3, index, entered[field])
            book.save(path)
            book.close()
            canonical = adapter.read_input(path, "test.power.national")
        outcome = calculator.calculate(canonical, calculated_at=datetime(2026, 11, 30, tzinfo=timezone.utc))
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("53.06"))
        self.assertEqual(outcome.evidence.input_snapshot.period.start.year, 2026)
        entries = json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
        source, = [entry for entry in entries if entry.get("verification_id")]
        self.assertEqual(source["factor_year"], 2023)
        self.assertEqual(source["source_edition_year"], 2026)
        self.assertEqual(source["publication_date"], "2025-12-31")
        self.assertEqual(source["source_available_from"], "2026-03-01")
        self.assertEqual(source["selected_as_of"], "2026-11-30")
        self.assertEqual(source["original_unit"], "kgCO₂/kWh")
        self.assertIn("t20251231_1139517", source["publication_source_url"])
        parameter, = [item for item in outcome.parameter_snapshots if item.national_factor is not None]
        evidence = parameter.national_factor
        self.assertEqual(evidence.verification_id, source["verification_id"])
        self.assertEqual(evidence.published_at, date(2025, 12, 31))
        self.assertEqual((evidence.original_value, evidence.original_unit), ("0.5306", "kgCO₂/kWh"))
        self.assertEqual((evidence.binding_id, evidence.binding_revision),
                         (source["binding_id"], source["binding_revision"]))
        self.assertEqual((evidence.asset_version, evidence.asset_sha256),
                         (source["asset_version"], source["asset_sha256"]))
        self.assertRegex(evidence.asset_sha256, "^[0-9a-f]{64}$")

    def test_production_power_factor_rejects_stale_ids_and_source_release_gap(self):
        standard = "gbt_32151_52_2025"
        calculator = EnterpriseCalculator(standard)
        row = {"amount": "100", "factor_region": "全国", "factor_factor_basis": "国家库"}
        def calculate(at, changes=None):
            entered = row | (changes or {})
            item = EnterpriseInput.make(standard, "test.power.release", HEADER, {"power_in": [entered]})
            return calculator.calculate(item, calculated_at=datetime.fromisoformat(at))

        last_snapshot = calculate("2025-12-30T12:00:00+08:00")
        self.assertTrue(last_snapshot.successful, last_snapshot.problems)
        self.assertEqual(last_snapshot.result.total_amount, Decimal("53.66"))
        for at in ("2025-12-30T16:00:00+00:00", "2026-02-28T23:59:59+08:00"):
            with self.subTest(at=at):
                missing = calculate(at)
                self.assertTrue(missing.blocked)
                self.assertIn("国家库版本尚未收录", missing.problems[0].message)
        current = calculate("2026-02-28T16:00:00+00:00")
        self.assertTrue(current.successful, current.problems)
        self.assertEqual(current.result.total_amount, Decimal("53.06"))
        for changes in ({"factor_region": "宁夏"}, {"factor_region": "华北"},
                        {"factor_factor_basis": "国家库：ncsc-2026-elec-2023-national-residual"},
                        {"factor_factor_basis": "国家库：ncsc-2026-elec-2023-national-fossil"},
                        {"factor_factor_basis": "国家库：ncsc-2025-elec-2022-national-average"}):
            with self.subTest(changes=changes):
                missing = calculate("2026-11-30T15:00:00+08:00", changes)
                self.assertTrue(missing.blocked)
                self.assertIn("未找到", missing.problems[0].message)

    def test_production_power_bindings_respect_old_and_current_grid_boundaries(self):
        old = "gbt_32151_3_2015"
        current = "gbt_32151_45_2024"
        row = {"quantity": "10", "factor_region": "西北", "factor_factor_basis": "国家库"}
        older = self.calculate(old, "bought_power", row)
        self.assertTrue(older.successful, older.problems)
        self.assertEqual(older.result.total_amount, Decimal("5.543"))
        for region in ("华中", "西南", "全国"):
            with self.subTest(region=region):
                self.assertTrue(self.calculate(old, "bought_power", row | {"factor_region": region}).blocked)
        newer = self.calculate(current, "power_in", {
            "amount": "10", "factor_region": "西南", "factor_factor_basis": "国家库",
        })
        self.assertTrue(newer.successful, newer.problems)
        self.assertEqual(newer.result.total_amount, Decimal("2.472"))

    def test_production_power_buy_and_export_are_independent_roles(self):
        standard = "gbt_32151_29_2024"
        row = {"amount": "10", "factor_region": "全国", "factor_factor_basis": "国家库"}
        entered = EnterpriseInput.make(standard, "test.power.net", HEADER, {
            "power_in": [row], "power_out": [row | {"amount": "4"}],
        })
        outcome = EnterpriseCalculator(standard).calculate(entered)
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("3.1836"))
        entries = json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
        self.assertEqual({(item["role"], item["direction"]) for item in entries if item.get("verification_id")},
                         {("power_in.factor", "purchase"), ("power_out.factor", "export")})

    def test_production_requirements_for_market_and_geographic_electricity_remain_distinct(self):
        standard = "gbt_32151_42_2024"
        calculator = EnterpriseCalculator(standard)
        regular = {"amount": "100", "factor_region": "全国", "factor_factor_basis": "国家库"}
        green = {"amount": "40", "power_accounting_scope": MARKET_POWER,
                 "power_scope_evidence": "合成合同｜合成结算单｜合成绿证"}
        market = regular | {"amount": "60", "power_accounting_scope": RESIDUAL_POWER}
        def run(purchases, exports=()):
            value = EnterpriseInput.make(standard, "test.power.market", HEADER, {
                "power_in": purchases, "power_out": list(exports),
            })
            return calculator.calculate(value, calculated_at=datetime(2026, 11, 30, tzinfo=timezone.utc))

        self.assertTrue(run([regular]).blocked)
        geographic = run([regular | {"power_accounting_scope": GEOGRAPHIC_POWER}])
        self.assertTrue(geographic.successful, geographic.problems)
        self.assertEqual(geographic.result.total_amount, Decimal("53.06"))
        correct = run([market, green])
        self.assertTrue(correct.successful, correct.problems)
        self.assertEqual(correct.result.total_amount, Decimal("36.576"))
        evidence = json.loads(correct.evidence.provenance_snapshot_json)["parameters"]
        self.assertTrue(any(item.get("subject") == RESIDUAL_SUBJECT and item["value"] == "0.6096"
                            for item in evidence))
        self.assertTrue(any(item.get("factor_evidence") == green["power_scope_evidence"] for item in evidence))
        exported = regular | {"amount": "5", "power_accounting_scope": GEOGRAPHIC_POWER}
        with_export = run([market, green | {"power_scope_evidence": "合成合同｜合成交易结算单"}], [exported])
        self.assertTrue(with_export.successful, with_export.problems)
        self.assertEqual(with_export.result.total_amount, Decimal("33.923"))
        self.assertTrue(with_export.result.algorithm_version.endswith("-NCSC2"))
        evidence = json.loads(with_export.evidence.provenance_snapshot_json)["parameters"]
        self.assertEqual(
            {(item["direction"], item["subject"], item["value"]) for item in evidence if item.get("verification_id")},
            {("purchase", RESIDUAL_SUBJECT, "0.6096"), ("export", "electricity", "0.5306")},
        )
        for rows, exports in (
            ([market], ()),
            ([market, green | {"power_scope_evidence": "只填绿证"}], ()),
            ([market | {"factor_factor_basis": "国家库：ncsc-2026-elec-2023-national-average"}, green], ()),
            ([market | {"power_accounting_scope": GEOGRAPHIC_POWER}, green], ()),
            ([market, green], [market]),
        ):
            with self.subTest(rows=rows, exports=exports):
                self.assertTrue(run(rows, exports).blocked)

    def test_legacy_and_current_zero_power_use_the_same_evidence(self):
        market = "已执行结算的市场化非化石电"
        for standard, table, amount, category, explicit_scope, proof in (
            ("gbt_32151_4_2026", "bought_power", "quantity", market, MARKET_POWER, "合成合同｜合成结算单"),
            ("gbt_32151_4_2026", "bought_power", "quantity", DIRECT_NONFOSSIL_POWER, DIRECT_NONFOSSIL_POWER, "合成月度电量记录"),
            ("gbt_32151_5_2026", "bought_power", "quantity", market, MARKET_POWER, "合成合同｜合成结算单｜合成绿证"),
            ("gbt_32151_51_2025", "power_in", "amount", "符合条件的市场化非化石购电", MARKET_POWER,
             "合成合同｜合成结算单｜合成绿证"),
            ("gbt_32151_51_2025", "power_in", "amount", DIRECT_NONFOSSIL_POWER, DIRECT_NONFOSSIL_POWER, "合成月度电量记录｜合成绿证"),
            ("gbt_32151_54_2025", "power_in", "amount", "购入电量采用适用绿证", None, "合成购入凭据及绿证"),
        ):
            with self.subTest(standard=standard, category=category):
                module = industry_module(standard)
                calculator = EnterpriseCalculator(standard)
                records = InMemoryRecordRepository()
                use_case = FormalAccountingUseCase(calculator, records)
                codec = EnterpriseCodec(standard, lambda: module)
                header = HEADER | ({"ccus": "无"} if standard == "gbt_32151_4_2026" else
                                   {"electrode_overlap": "无"} if standard == "gbt_32151_5_2026" else {})
                for attributes in ({"power_category": category}, *([{"power_accounting_scope": explicit_scope}] if explicit_scope else [])):
                    row = {amount: "4", "factor": "0"} | attributes
                    draft = EnterpriseInput.make(standard, "test.zero-power-draft", header, {table: [row]})
                    loaded = codec.decode_canonical_input(codec.encode_canonical_input(draft))
                    self.assertTrue(use_case.calculate(loaded).blocked)
                    accepted = EnterpriseInput.make(standard, "test.zero-power-proof", header,
                                                    {table: [row | {"power_scope_evidence": proof}]})
                    outcome = use_case.calculate(accepted)
                    self.assertTrue(outcome.successful, outcome.problems)
                    self.assertEqual(outcome.result.total_amount, Decimal(0))
                    self.assertTrue(outcome.record.algorithm_version.endswith("-NCSC2"))
                    self.assertTrue(any(item.get("factor_evidence") == proof
                                        for item in json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]))

    def test_previous_workbook_power_category_loads_and_requires_adoption_evidence(self):
        standard = "gbt_32151_4_2026"
        calculator = EnterpriseCalculator(standard)
        adapter = EnterpriseWorkbookAdapter(standard, calculator)
        form = annual_factor_form(standard, industry_module(standard).FORM_SPEC)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "上版购电模板.xlsx"
            adapter.write_template(path)
            header = {"year": 2026, "scope_confirmed": "是", "ccus": "无"}
            purchase = {"quantity": 4, "factor": 0, "power_category": "已执行结算的市场化非化石电"}
            book = load_workbook(path)
            for row, (field, _, _) in enumerate((*COMMON_FIELDS, *form["headers"]), 2):
                if field in header:
                    book["企业信息"].cell(row, 2, header[field])
            for key, sheet, _, fields in template_tables(form):
                if key == "bought_power":
                    purchase_sheet = book[sheet]
                    for column, (field, _, _) in enumerate(fields, 1):
                        if field in purchase:
                            purchase_sheet.cell(3, column, purchase[field])
                        if field == PROOF_COLUMN[0]:
                            proof_cell = purchase_sheet.cell(3, column)
                            purchase_sheet.cell(2, column, PROOF_COLUMN[1])
                    break
            book.save(path)
            old = adapter.read_input(path, "test.legacy-zero-workbook")
            self.assertTrue(calculator.calculate(old).blocked)
            proof_cell.value = "验收合同｜验收月度结算凭证"
            book.save(path)
            book.close()
            preview = adapter.import_preview(path, "test.legacy-zero-workbook-reviewed")
        self.assertTrue(preview.successful, preview.problems)
        self.assertEqual(preview.result.total_amount, Decimal(0))

    def test_residual_mandate_and_geographic_choice_use_actual_role_criteria(self):
        row = {"amount": "100", "factor_region": "全国", "factor_factor_basis": "国家库"}
        gypsum = self.calculate(GYPSUM, "power_in", row | {"power_accounting_scope": RESIDUAL_POWER})
        self.assertTrue(gypsum.successful, gypsum.problems)
        self.assertEqual(gypsum.result.total_amount, Decimal("60.96"))
        self.assertTrue(self.calculate(GYPSUM, "power_in", row | {"power_accounting_scope": GEOGRAPHIC_POWER}).blocked)

        aluminium = "gbt_32151_4_2026"
        purchase = {"quantity": "100", "factor_region": "宁夏", "factor_factor_basis": "国家库",
                    "power_accounting_scope": GEOGRAPHIC_POWER}
        value = EnterpriseInput.make(aluminium, "test.aluminium.electricity", HEADER | {"ccus": "无"},
                                     {"bought_power": [purchase]})
        provincial = EnterpriseCalculator(aluminium).calculate(value)
        self.assertTrue(provincial.successful, provincial.problems)
        self.assertEqual(provincial.result.total_amount, Decimal("61.87"))

        furniture = "gbt_32151_20_2024"
        fallback = purchase | {"factor_region": "全国", "power_accounting_scope": NATIONAL_FALLBACK_POWER,
                               "power_fallback_proof": "华中｜合成供电凭证显示重庆生产地"}
        adopted = self.calculate(furniture, "bought_power", fallback)
        self.assertTrue(adopted.successful, adopted.problems)
        self.assertEqual(adopted.result.total_amount, Decimal("53.06"))
        self.assertTrue(self.calculate(furniture, "bought_power", fallback | {"power_fallback_proof": "西北｜合成依据"}).blocked)

    def test_source_aware_workbook_accepts_previous_columns_and_requires_market_scope_for_adoption(self):
        standard = GYPSUM
        formula = industry_module(standard).FORM_SPEC
        with TemporaryDirectory() as folder:
            path = Path(folder) / "原版国家库模板.xlsx"
            write_enterprise_template(path, standard, formula)
            book = load_workbook(path)
            self.assertEqual(book["_template"]["A1"].value, SOURCE_AWARE_ENTERPRISE_TEMPLATE)
            book["企业信息"]["B2"] = 2026
            book["企业信息"]["B4"] = "是"
            for table, name, _, fields in template_tables(annual_factor_form(standard, formula)):
                sheet = book[name]
                for index, (field, _, _) in reversed(tuple(enumerate(fields, 1))):
                    if field in SCOPE_COLUMNS:
                        sheet.delete_cols(index)
                if table == "power_in":
                    values = {"amount": 100, "factor_region": "全国", "factor_factor_basis": "国家库"}
                    old_fields = [field for field, _, _ in fields if field not in SCOPE_COLUMNS]
                    for index, field in enumerate(old_fields, 1):
                        if field in values:
                            sheet.cell(3, index, values[field])
            book.save(path)
            book.close()
            adapter = EnterpriseWorkbookAdapter(standard, EnterpriseCalculator(standard))
            imported = adapter.import_preview(path, "test.power.previous-columns")
        self.assertTrue(imported.blocked)
        self.assertIn("请填写电力核算口径", imported.problems[0].message)

    def test_legacy_default_cannot_pass_from_workbook_or_reopened_project(self):
        module = industry_module(GYPSUM)
        form = module.FORM_SPEC
        with TemporaryDirectory() as folder:
            path = Path(folder) / "legacy.xlsx"
            write_enterprise_template(path, GYPSUM, form)
            book = load_workbook(path)
            self.assertEqual(book["_template"]["A1"].value, SOURCE_AWARE_ENTERPRISE_TEMPLATE)
            book["_template"]["A1"] = (
                EXTENDED_ENTERPRISE_TEMPLATE if form.get("legacy_omitted_tables") else LEGACY_ENTERPRISE_TEMPLATE
            )
            for key, sheet, _, fields in template_tables(form):
                page = book[sheet]
                if page.max_column > len(fields):
                    page.delete_cols(len(fields) + 1, page.max_column - len(fields))
                if key == "heat_in":
                    for col, (field, _, _) in enumerate(fields, 1):
                        if field in {"amount", "factor"}:
                            page.cell(3, col, {"amount": 10, "factor": 0.11}[field])
            book["企业信息"]["B2"] = 2026
            book["企业信息"]["B4"] = "是"
            book.save(path)
            book.close()
            header, tables = read_enterprise_template(path, GYPSUM, form)
            self.assertEqual(tables["heat_in"][0]["factor"], "0.11")
            canonical = EnterpriseInput.make(GYPSUM, "test.input", header, tables)
            codec = EnterpriseCodec(GYPSUM, lambda: module)
            restored = codec.decode_canonical_input(codec.encode_canonical_input(canonical))
            self.assertEqual(restored, canonical)
            outcome = EnterpriseCalculator(GYPSUM).calculate(restored)
            self.assertTrue(outcome.blocked)
            self.assertIn("旧缺省值", outcome.problems[0].message)

    def test_eligible_supplier_and_measurement_remain_accepted(self):
        for basis in ("实测：供热方热力检测单 HH-007", "供热方：供热方同源报告 HH-007"):
            with self.subTest(basis=basis):
                row = {"amount": "10", "factor": "0.11", "factor_factor_basis": basis}
                outcome = self.calculate(GYPSUM, "heat_in", row)
                self.assertTrue(outcome.successful, outcome.problems)
                self.assertEqual(outcome.result.total_amount, Decimal("1.1"))
                frozen = json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
                self.assertTrue(any(entry.get("source") == basis for entry in frozen))

    def test_verified_match_has_exact_role_and_frozen_original_evidence(self):
        entry = NationalDefaultFactor(
            "test.heat", "factor.test.heat", Decimal("0.125"), "tCO₂/GJ", Decimal("0.125"), "tCO₂/GJ",
            "source.test", "test.version", "https://example.com/test", "合成测试表格第 9 行", 2026,
            date(2026, 1, 1), date(2026, 12, 31), "仅用于核对测试条件", "仅用于测试的适用性依据",
        )
        with patch("packages.standards.industry_factor_policy.resolve_national_default", return_value=entry) as select:
            row = {"amount": "10", "factor_factor_basis": "国家库"}
            outcome = self.calculate(GYPSUM, "heat_in", row)
            self.assertTrue(outcome.successful, outcome.problems)
            self.assertEqual(select.call_args.args[:3], (GYPSUM, "heat_in.factor", "heat"))
            self.assertEqual(select.call_args.kwargs["direction"], "purchase")
            self.assertEqual(outcome.result.total_amount, Decimal("1.25"))
            snapshot, = [item for item in outcome.parameter_snapshots if item.factor_id == "factor.test.heat"]
            self.assertEqual(snapshot.factor_year, 2026)
            self.assertEqual(snapshot.selection_method.value, "USER_SELECTED_LIBRARY_VALUE")
            record = json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
            self.assertTrue(any(item.get("official_url") == entry.source_url for item in record))
            outdated = self.calculate(GYPSUM, "heat_in", row | {"factor": "0.11"})
            self.assertTrue(outdated.blocked)
            self.assertIn("已填数值与所选国家库条目不同", outdated.problems[0].message)

    def test_registry_miss_has_no_standard_value_fallback(self):
        row = {"amount": "10", "factor": "0.11", "factor_factor_basis": "国家库"}
        with patch("packages.standards.industry_factor_policy.resolve_national_default", return_value=None):
            outcome = self.calculate(GYPSUM, "heat_in", row)
        self.assertTrue(outcome.blocked)
        self.assertIn("未找到", outcome.problems[0].message)

    def test_tj_factor_conversion_preserves_gas_and_activity_dimension(self):
        with localcontext() as context:
            context.prec = 2
            _check_conversion(Decimal("96.2"), "tCO₂/TJ", Decimal("0.0962"), "tCO₂/GJ")
            for value, unit in (("0.962", "tCO₂/GJ"), ("0.0962", "tC/GJ"), ("0.0962", "tCO₂/t")):
                with self.subTest(value=value, unit=unit), self.assertRaises(ValueError):
                    _check_conversion(Decimal("96.2"), "tCO₂/TJ", Decimal(value), unit)

    def test_cement_alternative_fuel_looks_up_the_actual_material(self):
        standard = "gbt_32151_8_2023"
        table = "alternative_fuel_heat"
        row = {"material_name": "旧轮胎", "quantity": "2", "ncv": "8", "non_biogenic_pct": "25"}
        asset = {
            "asset_version": "test-only",
            "entries": [{
                "verification_id": "test.tyres", "factor_id": "factor.test.tyres",
                "value": "100", "unit": "tCO₂/TJ", "source_id": "source.test", "source_version": "test.version",
                "source_url": "https://example.invalid/factor/tyres", "source_location": "合成测试记录",
                "factor_year": None, "applicability": "仅用于替代燃料合成测试",
            }],
            "bindings": [{
                "verification_id": "test.tyres", "standard_id": standard, "role": f"{table}.factor",
                "subject_id": "旧轮胎", "valid_from": None, "valid_to": None, "direction": None,
                "region": None, "value": "0.1", "unit": "tCO₂/GJ", "applicability_evidence": "合成测试适用性依据",
            }],
        }
        with patch("packages.standards.national_default_factors._bindings", return_value=load_test_asset(json.dumps(asset))):
            mismatch = self.calculate(standard, table, row | {"factor_factor_basis": "国家库：煤制品"})
            self.assertTrue(mismatch.blocked)
            self.assertIn("与本行申报的替代燃料或废弃物名称不一致", mismatch.problems[0].message)
            unknown = self.calculate(standard, table, row | {"material_name": "废旧轮胎", "factor_factor_basis": "国家库"})
            self.assertTrue(unknown.blocked)
            self.assertIn("未找到", unknown.problems[0].message)
            for basis in ("国家库", "国家库：旧轮胎"):
                with self.subTest(basis=basis):
                    result = self.calculate(standard, table, row | {"factor_factor_basis": basis})
                    self.assertTrue(result.successful, result.problems)
                    self.assertEqual(result.result.total_amount, Decimal(0))
                    trace = json.loads(result.evidence.trace_snapshot_json)["separate_information"]
                    material, = [item for item in trace if item["label"] == "旧轮胎"]
                    self.assertEqual(Decimal(material["value"]), Decimal("0.4"))
                    evidence = json.loads(result.evidence.provenance_snapshot_json)["parameters"]
                    adopted, = [item for item in evidence if item.get("verification_id") == "test.tyres"]
                    self.assertEqual(adopted["subject"], "旧轮胎")
                    self.assertEqual(adopted["original_unit"], "tCO₂/TJ")

    def test_unverified_header_and_inspection_only_factors_stop(self):
        outcome = self.calculate("gbt_32151_45_2024", "ore", {
            "amount": "10", "factor": "0.11", "factor_factor_basis": "国家库：磷矿",
        })
        self.assertTrue(outcome.blocked)
        self.assertIn("请填写取值依据（实测）", outcome.problems[0].message)
        header = HEADER | {"electricity_factor": "0.11", "factor_source": "旧缺省因子"}
        value = EnterpriseInput.make("gbt_32151_2_2015", "test.input", header, {})
        outcome = EnterpriseCalculator(value.standard_id).calculate(value)
        self.assertTrue(outcome.blocked)
        self.assertIn("所在区域年平均供电排放因子", outcome.problems[0].message)

    def test_standard_formula_coefficients_are_used_and_frozen(self):
        cases = (
            ("gbt_32151_3_2015", "dolomite", "98", "0.478", "4.6844", "5.2.4.3 式（7）"),
            ("gbt_32151_14_2023", "oxalic_purity", "99.6", "0.698", "6.95208", "6.2.4.3 式（9）"),
        )
        for edition, table, purity, coefficient, total, clause in cases:
            with self.subTest(edition=edition):
                row = {"quantity": "10", "fraction": purity}
                result = self.calculate(edition, table, row)
                self.assertTrue(result.successful, result.problems)
                self.assertEqual(result.result.total_amount, Decimal(total))
                self.assertTrue(any(
                    item.selection_method.value == "STANDARD_REQUIRED" and item.value_used == Decimal(coefficient)
                    and item.source_location == clause for item in result.parameter_snapshots
                ))
                blocked = self.calculate(edition, table, row | {"factor": "0.5"})
                self.assertTrue(blocked.blocked)
                self.assertIn(f"按标准公式取 {coefficient}", blocked.problems[0].message)

    def test_legacy_subcalculation_preview_cannot_satisfy_formal_source_review(self):
        formulas = formulas_for(GYPSUM)
        power = next(formula for formula in formulas if formula.key == "power_in")
        with TemporaryDirectory() as folder:
            path = Path(folder) / "行业分项.xlsx"
            write_industry_template(path, GYPSUM, "建筑石膏", (power,))
            book = load_workbook(path)
            sheet = next(sheet for sheet in book if sheet.title != "_template")
            sheet.append(["合成购电演算", 10, 0.6])
            book.save(path)
            book.close()
            preview, = read_industry_workbook(path, GYPSUM, (power,))
            self.assertEqual(preview.amount, Decimal("6"))
            with self.assertRaisesRegex(ValueError, "标准、版本或工作表不匹配"):
                read_enterprise_template(path, GYPSUM, industry_module(GYPSUM).FORM_SPEC)
        for amount, basis in (("6", ""), ("6", "核算报告：分项试算"), ("0", "")):
            with self.subTest(amount=amount, basis=basis):
                outcome = self.calculate(GYPSUM, "verified_components", {
                    "power_in": amount, "power_in_factor_basis": basis,
                })
                self.assertTrue(outcome.blocked)
                self.assertIn("底层因子", outcome.problems[0].message)
        reviewed = self.calculate(GYPSUM, "verified_components", {
            "power_in": "6",
            "power_in_factor_basis": "核算报告：合成审核报告 E-01｜第 3 页购入电力｜合成因子附件 F-02",
        })
        self.assertTrue(reviewed.successful, reviewed.problems)
        self.assertEqual(reviewed.result.total_amount, Decimal("6"))
        proof, = [item for item in json.loads(reviewed.evidence.provenance_snapshot_json)["parameters"]
                  if item.get("factor_evidence")]
        self.assertEqual(proof["factor_evidence"], "合成因子附件 F-02")

    def test_calculated_factor_requires_underlying_values_and_sources(self):
        edition, table = "gbt_32151_3_2015", "dolomite_adopted"
        row = {"quantity": "10", "factor": "0.46844"}
        blocked = self.calculate(edition, table, row | {"factor_factor_basis": "计算：分项试算"})
        self.assertTrue(blocked.blocked)
        self.assertIn("底层取值及出处", blocked.problems[0].message)
        reviewed = self.calculate(edition, table, row | {
            "factor_factor_basis": "计算：式（7）｜合成批次检测单 M-01，纯度 98%，纯白云石系数 0.478",
        })
        self.assertTrue(reviewed.successful, reviewed.problems)
        self.assertEqual(reviewed.result.total_amount, Decimal("4.6844"))

    def test_equation_subtotals_review_each_input_including_zero(self):
        cases = (
            ("gbt_32151_48_2026", "flare_total", {"co2": "2", "methane": "0", "gwp": "28"},
             ("co2", "methane"), "2"),
            ("gbt_32151_54_2025", "waste_net", {"carbonate": "6", "sludge": "1"},
             ("carbonate", "sludge"), "5"),
        )
        for edition, table, row, fields, total in cases:
            with self.subTest(edition=edition):
                partial = row | {f"{fields[0]}_factor_basis": "核算报告：合成 AS-01｜首项｜检测及取值表 F-01"}
                blocked = self.calculate(edition, table, partial)
                self.assertTrue(blocked.blocked)
                self.assertIn("底层因子", blocked.problems[0].message)
                reviewed = self.calculate(edition, table, partial | {
                    f"{fields[1]}_factor_basis": "核算报告：合成 AS-01｜次项｜检测及取值表 F-02",
                })
                self.assertTrue(reviewed.successful, reviewed.problems)
                self.assertEqual(reviewed.result.total_amount, Decimal(total))

    def test_transport_combined_tables_resolve_the_actual_utility_direction(self):
        edition = "gbt_32151_27_2024"
        header = HEADER | {
            "transport_modes": "道路货运",
            "has_other_standard_emissions": "否",
            "absent_sources": "移动源燃料、固定源燃料、道路车辆尿素、购入热力、输出热力",
        }
        rows = [
            {"activity_id": "合成购电", "direction": "购入", "energy": "10", "factor_region": "合成区域",
             "factor_factor_basis": "国家库"},
            {"activity_id": "合成售电", "direction": "输出", "energy": "4", "factor_region": "合成区域",
             "factor_factor_basis": "国家库"},
        ]

        def supply_factor(*args, **scope):
            value = Decimal("0.5") if scope["direction"] == "purchase" else Decimal("0.3")
            return NationalDefaultFactor(
                "test.power", "factor.test.power", value, "tCO₂/MWh", value, "tCO₂/MWh",
                "source.test", "test.version", "https://example.com/test", "合成测试数据", 2026,
                date(2026, 1, 1), date(2026, 12, 31), "合成测试条件", "合成适用性依据",
            )

        value = EnterpriseInput.make(edition, "test.transport", header, {"power_metered": rows})
        with patch("packages.standards.industry_factor_policy.resolve_national_default", side_effect=supply_factor) as select:
            result = EnterpriseCalculator(edition).calculate(value)
        self.assertTrue(result.successful, result.problems)
        self.assertEqual(result.result.total_amount, Decimal("3.8"))
        self.assertEqual([call.kwargs["direction"] for call in select.call_args_list], ["purchase", "export"])
