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
from packages.application.industry_review import formulas_for
from packages.application.industry_workbook import read_industry_workbook, write_industry_template
from packages.standards.industry_electricity_scope import (
    GEOGRAPHIC_POWER, MARKET_POWER, NATIONAL_FALLBACK_POWER, RESIDUAL_POWER, RESIDUAL_SUBJECT, SCOPE_COLUMNS,
)
from packages.standards.industry_factor_policy import annual_factor_form
from packages.standards.national_default_factors import NationalDefaultFactor, _check_conversion, _load_asset


GYPSUM = "gbt_32151_39_2025"
HEADER = {"year": "2026", "scope_confirmed": True}


class NationalAnnualFactors(TestCase):
    def calculate(self, standard, table, row):
        value = EnterpriseInput.make(standard, "test.input", HEADER, {table: [row]})
        return EnterpriseCalculator(standard).calculate(value)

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
        for rows, exports in (
            ([market], ()),
            ([market, green | {"power_scope_evidence": "只填绿证"}], ()),
            ([market | {"factor_factor_basis": "国家库：ncsc-2026-elec-2023-national-average"}, green], ()),
            ([market | {"power_accounting_scope": GEOGRAPHIC_POWER}, green], ()),
            ([market, green], [market]),
        ):
            with self.subTest(rows=rows, exports=exports):
                self.assertTrue(run(rows, exports).blocked)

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
        with patch("packages.standards.national_default_factors._bindings", return_value=_load_asset(json.dumps(asset))):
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
