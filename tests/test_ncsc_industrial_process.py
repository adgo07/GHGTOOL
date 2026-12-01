"""Use the checked national rows through the annual chemical accounting path."""

from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from openpyxl import load_workbook

from packages.application.enterprise_accounting import COMMON_FIELDS, EnterpriseCalculator, EnterpriseInput, industry_module
from packages.application.enterprise_workbook import EnterpriseWorkbookAdapter, template_tables
from packages.application.formal_accounting import FormalAccountingUseCase
from packages.persistence import InMemoryRecordRepository
from packages.standards.industry_factor_policy import annual_factor_form


CHEMICAL = "gbt_32151_10_2023"
LIVESTOCK = "gbt_32151_22_2024"
FOOD = "gbt_32151_25_2024"
DATE = datetime(2026, 11, 30, tzinfo=timezone.utc)
HEADER = {"year": "2026", "scope_confirmed": True, "nitric_activity": "否"}
CARBONATE = {
    "flow_id": "脱硫批次 A", "carbonate_species": "CaCO3", "mass": "10",
    "purity_pct": "80", "factor_factor_basis": "国家库",
}
ADIPIC = {
    "flow_id": "己二酸工段 A", "production": "2", "adipic_process": "环己烷路线，硝酸氧化",
    "generation_monitoring": "无实时监测条件", "monitoring_evidence": "验收情景监测条件记录 M-1",
    "formation_factor_basis": "国家库", "removal_pct": "80",
    "removal_pct_factor_basis": "实测：验收情景检测报告 M-2", "use_pct": "50",
}


def sector_header(standard, table):
    module = industry_module(standard)
    active_source = table.split("__", 1)[0]
    absent = "、".join(label for source, label in module.sources.items() if source != active_source)
    result = {"year": "2026", "scope_confirmed": True, "has_other_standard_emissions": "否", "absent_sources": absent}
    if standard == LIVESTOCK:
        result["has_biogas_flare"] = "否"
    return result


class NationalIndustrialProcessTests(TestCase):
    def setUp(self):
        self.calculator = EnterpriseCalculator(CHEMICAL)
        self.records = InMemoryRecordRepository()
        self.formal = FormalAccountingUseCase(self.calculator, self.records)

    def calculate(self, table, row, *, calculated_at=DATE):
        canonical = EnterpriseInput.make(CHEMICAL, "test.national-process", HEADER, {table: [row]})
        return self.formal.calculate(canonical, calculated_at=calculated_at)

    def test_carbonate_pure_component_rate_is_frozen_and_keeps_batch_purity(self):
        annual = annual_factor_form(CHEMICAL, industry_module(CHEMICAL).FORM_SPEC)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "碳酸盐.xlsx"
            adapter = EnterpriseWorkbookAdapter(CHEMICAL, self.calculator)
            adapter.write_template(path)
            workbook = load_workbook(path)
            for index, (field, _, _) in enumerate((*COMMON_FIELDS, *annual["headers"]), 2):
                if field in HEADER:
                    workbook["企业信息"].cell(index, 2, "是" if HEADER[field] is True else HEADER[field])
            for table, sheet, _, fields in template_tables(annual):
                if table == "carbonate":
                    for index, (field, _, _) in enumerate(fields, 1):
                        if field in CARBONATE:
                            workbook[sheet].cell(3, index, CARBONATE[field])
            workbook.save(path)
            workbook.close()
            canonical = adapter.read_input(path, "test.national-carbonate-excel")

        outcome = self.formal.calculate(canonical, calculated_at=DATE)
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("3.5200"))
        adopted, = [item for item in json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
                    if item.get("verification_id")]
        self.assertEqual(adopted["verification_id"], "ncsc-2026-process-carbonates-use-caco3")
        self.assertEqual(adopted["original_unit"], "tCO₂/t carbonate")
        self.assertEqual(adopted["value"], "0.440")
        self.assertIsNone(adopted["factor_year"])
        self.assertEqual(adopted["source_available_from"], "2026-03-01")
        self.assertEqual(len(self.records.list_all()), 1)

    def test_old_chemical_template_keeps_its_documented_factor_path(self):
        formula = industry_module(CHEMICAL).FORM_SPEC
        missing = formula["legacy_optional_table_columns"]
        annual = annual_factor_form(CHEMICAL, formula)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "旧化工模板.xlsx"
            adapter = EnterpriseWorkbookAdapter(CHEMICAL, self.calculator)
            adapter.write_template(path)
            workbook = load_workbook(path)
            for index, (field, _, _) in enumerate((*COMMON_FIELDS, *annual["headers"]), 2):
                if field in HEADER:
                    workbook["企业信息"].cell(index, 2, "是" if HEADER[field] is True else HEADER[field])
            for table, sheet, _, fields in template_tables(annual):
                if table not in missing:
                    continue
                for index in range(len(fields), 0, -1):
                    if fields[index - 1][0] in missing[table]:
                        workbook[sheet].delete_cols(index)
                if table == "carbonate":
                    entered = CARBONATE | {"factor": "0.440", "factor_factor_basis": "供应商：验收情景检测单 C-1"}
                    preceding = [field for field, _, _ in fields if field not in missing[table]]
                    for index, field in enumerate(preceding, 1):
                        if field in entered:
                            workbook[sheet].cell(3, index, entered[field])
            workbook.save(path)
            workbook.close()
            canonical = adapter.read_input(path, "test.legacy-carbonate-excel")
        outcome = self.formal.calculate(canonical, calculated_at=DATE)
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("3.5200"))
        entries = json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
        self.assertFalse(any(entry.get("verification_id") for entry in entries))

    def test_adipic_generation_retains_treatment_and_usage_and_requires_monitoring_evidence(self):
        outcome = self.calculate("adipic_n2o", ADIPIC)
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("111.6"))
        adopted, = [item for item in json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
                    if item.get("verification_id")]
        self.assertEqual(adopted["verification_id"], "ncsc-2026-process-adipic-acid-cyclohexane")
        self.assertEqual(adopted["original_unit"], "kgN₂O/t Adipic Acid")
        self.assertEqual(adopted["factor_evidence"], ADIPIC["monitoring_evidence"])
        for change in (
            {"generation_monitoring": "具备实时监测条件"},
            {"monitoring_evidence": ""},
            {"adipic_process": "其他工艺"},
            {"formation_factor_basis": "国家库：ncsc-2026-process-adipic-acid-cyclohexanol"},
        ):
            with self.subTest(change=change):
                self.assertTrue(self.calculate("adipic_n2o", ADIPIC | change).blocked)
        self.assertEqual(len(self.records.list_all()), 1)

    def test_carbonate_rejects_uptake_scope_mismatched_species_range_and_pre_release(self):
        for change in (
            {"carbonate_species": "", "factor": "0.440"},
            {"factor_factor_basis": "国家库：ncsc-2026-process-carbonation-uptake-caco3"},
            {"carbonate_species": "MgCO3", "factor_factor_basis": "国家库：CaCO3"},
            {"factor_factor_basis": "国家库：ncsc-2026-process-carbonates-use-ankerite"},
            {"factor": "0.45"},
        ):
            with self.subTest(change=change):
                self.assertTrue(self.calculate("carbonate", CARBONATE | change).blocked)
        pre_release = datetime(2025, 1, 9, 15, 59, tzinfo=timezone.utc)
        self.assertTrue(self.calculate("carbonate", CARBONATE, calculated_at=pre_release).blocked)
        self.assertEqual(self.records.list_all(), ())

    def test_livestock_uses_species_and_stage_for_both_stock_paths(self):
        calculator = EnterpriseCalculator(LIVESTOCK)
        row = {
            "activity_id": "验收情景动物群组", "factor_factor_basis": "国家库", "animal_species": "奶牛",
            "animal_stage": "当年生", "enteric_fallback_reason": "验收情景无测定结果且缺实际采食数据",
        }
        base = sector_header(LIVESTOCK, "enteric__annual_stock")
        for table, quantity in (
            ("enteric__annual_stock", {"stock": "10"}),
            ("enteric__short_cycle", {"animals": "3650", "days": "1"}),
        ):
            with self.subTest(table=table):
                canonical = EnterpriseInput.make(LIVESTOCK, "test.national-enteric", base, {table: [row | quantity]})
                outcome = calculator.calculate(canonical, calculated_at=DATE)
                self.assertTrue(outcome.successful, outcome.problems)
                self.assertEqual(outcome.result.total_amount, Decimal("6.1101"))
                adopted, = [item for item in json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
                            if item.get("verification_id")]
                self.assertEqual(adopted["subject"], "奶牛／当年生")
                self.assertEqual(adopted["original_value"], "21.9")
                self.assertEqual(adopted["original_unit"], "kgCH₄/(head·year)")
        for change in ({"animal_stage": "未指定"}, {"enteric_fallback_reason": ""},
                       {"factor_factor_basis": "国家库：猪／未指定"}):
            canonical = EnterpriseInput.make(LIVESTOCK, "test.national-enteric", base,
                                             {"enteric__annual_stock": [row | {"stock": "10"} | change]})
            self.assertTrue(calculator.calculate(canonical, calculated_at=DATE).blocked)
        early = EnterpriseInput.make(LIVESTOCK, "test.national-enteric-old", base | {"year": "2025"},
                                     {"enteric__annual_stock": [row | {"stock": "10"}]})
        outcome = calculator.calculate(early, calculated_at=datetime(2025, 12, 31, tzinfo=timezone.utc))
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("6.1101"))
        parameters = json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
        old_factor, = [factor for factor in parameters if factor.get("verification_id")]
        self.assertEqual(old_factor["verification_id"], "ncsc-2025-historical-agriculture-0f0d5bce48ac139b")
        self.assertEqual(old_factor["original_unit"], "kgCH₄/ (年·头或只)")
        self.assertEqual(old_factor["source_available_from"], "2025-01-10")
        self.assertIsNone(old_factor["publication_date"])

    def test_food_carbonate_uses_exact_approved_pure_species(self):
        calculator = EnterpriseCalculator(FOOD)
        base = sector_header(FOOD, "carbonates__carbonates")
        row = {"activity_id": "验收情景碳酸盐", "carbonate_species": "CaCO3", "mass": "10",
               "purity": "80", "factor_factor_basis": "国家库"}
        def calculate(changes):
            canonical = EnterpriseInput.make(FOOD, "test.national-food", base, {"carbonates__carbonates": [row | changes]})
            return calculator.calculate(canonical, calculated_at=DATE)
        outcome = calculate({})
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("3.5200"))
        lithium = calculate({"carbonate_species": "Li2CO3"})
        self.assertTrue(lithium.successful, lithium.problems)
        self.assertEqual(lithium.result.total_amount, Decimal("4.7600"))
        self.assertTrue(calculate({"carbonate_species": "Li2CO3", "factor": "0.596"}).blocked)

    def test_manure_uses_exact_province_group_and_n2o_source_only_for_direct(self):
        calculator = EnterpriseCalculator(LIVESTOCK)
        row = {"activity_id": "验收情景养殖地", "animal_species": "奶牛", "manure_region": "华东",
               "manure_fallback_reason": "验收情景缺少本场管理分配数据", "stock": "10"}

        def calculate(table, changes):
            canonical = EnterpriseInput.make(
                LIVESTOCK, "test.national-manure", sector_header(LIVESTOCK, table), {table: [row | changes]},
            )
            return calculator.calculate(canonical, calculated_at=DATE)

        methane = {"factor_factor_basis": "国家库"}
        outcome = calculate("manure_ch4__annual_stock", methane)
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("2.32407"))
        for invalid in ({"manure_region": "华南"}, {"animal_species": "水牛", "manure_region": "华北"},
                        {"manure_fallback_reason": ""}):
            self.assertTrue(calculate("manure_ch4__annual_stock", methane | invalid).blocked)
        nitrous = {"direct_factor_basis": "国家库", "indirect": "0.100",
                   "indirect_factor_basis": "计算：式（13）｜验收情景对应粪便管理资料"}
        outcome = calculate("manure_n2o__annual_stock", nitrous)
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("5.91045"))
        entries = json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
        factor, = [entry for entry in entries if entry.get("verification_id")]
        self.assertEqual((factor["role"], factor["region"], factor["original_value"]),
                         ("manure_n2o__annual_stock.direct", "华东", "2.065"))
        reused = {"indirect_factor_basis": f"国家库：{factor['verification_id']}", "indirect": "2.065"}
        self.assertTrue(calculate("manure_n2o__annual_stock", nitrous | reused).blocked)

    def test_pure_carbonate_defaults_keep_each_industrial_formula_boundary(self):
        header = {"year": "2026", "scope_confirmed": True}
        factor = {"carbonate_species": "CaCO3", "factor_factor_basis": "国家库"}
        fraction = {"carbonate_species": "CaCO3", "co2_fraction_factor_basis": "国家库"}
        tested_conversion = "实测：验收情景对应实测分解率"
        decomposed = {"mass": "100", "fraction": "25", "decomposed": "80"} | factor
        cases = (
            ("gbt_32151_7_2023", "carbonate_component",
             {"ore_t": "100", "component_pct": "25", "calcined_pct": "80"} | factor, "8.80000"),
            ("gbt_32151_17_2023", "carbonate_process_co2e",
             {"quantity": "100", "purity": "25", "decomposition": "100",
              "decomposition_factor_basis": tested_conversion} | fraction, "11.00000"),
            ("gbt_32151_33_2025", "carbonate", decomposed, "8.80000"),
            ("gbt_32151_35_2025", "carbonate", decomposed, "8.80000"),
            ("gbt_32151_36_2024", "carbonate", decomposed, "8.80000"),
            ("gbt_32151_45_2024", "carbonate", {"mass": "100", "purity": "25"} | factor, "11.00000"),
            ("gbt_32151_46_2024", "carbonate", {"mass": "100", "purity": "25"} | factor, "11.00000"),
        )
        for standard, table, source, expected in cases:
            with self.subTest(standard=standard):
                value = EnterpriseInput.make(standard, "test.process-carbonate", header, {table: [source]})
                result = EnterpriseCalculator(standard).calculate(value, calculated_at=DATE)
                self.assertTrue(result.successful, result.problems)
                self.assertEqual(result.result.total_amount, Decimal(expected))
                entries = json.loads(result.evidence.provenance_snapshot_json)["parameters"]
                adopted, = [entry for entry in entries if entry.get("verification_id")]
                self.assertEqual(adopted["verification_id"], "ncsc-2026-process-carbonates-use-caco3")
        phosphate = "gbt_32151_45_2024"
        ore = EnterpriseInput.make(phosphate, "test.phosphate-ore", header, {"ore": [{
            "amount": "100", "factor": "0.440", "factor_factor_basis": "国家库：ncsc-2026-process-carbonates-use-caco3",
        }]})
        self.assertTrue(EnterpriseCalculator(phosphate).calculate(ore, calculated_at=DATE).blocked)

    def test_mining_releases_and_absorbs_using_separate_verified_tables(self):
        standard = "gbt_32151_28_2024"
        calculator = EnterpriseCalculator(standard)
        header = {"year": "2026", "scope_confirmed": True}
        released = {"quantity": "100", "purity": "25", "decomposition": "80", "carbonate_species": "CaCO3",
                    "co2_fraction_factor_basis": "国家库", "decomposition_factor_basis": "实测：验收情景实测分解率"}
        absorbed = {"quantity": "10", "purity": "25", "carbonate_species": "CaCO3", "co2_fraction_factor_basis": "国家库"}

        def calculate(changes):
            value = EnterpriseInput.make(standard, "test.mining-carbonate", header, {
                "carbonate_decomposition": [released], "carbonation": [absorbed | changes],
            })
            return calculator.calculate(value, calculated_at=DATE)

        result = calculate({})
        self.assertTrue(result.successful, result.problems)
        self.assertEqual(result.result.total_amount, Decimal("7.7"))
        entries = json.loads(result.evidence.provenance_snapshot_json)["parameters"]
        by_role = {item["role"]: item["verification_id"] for item in entries if item.get("verification_id")}
        self.assertEqual(by_role, {
            "carbonate_decomposition.co2_fraction": "ncsc-2026-process-carbonates-use-caco3",
            "carbonation.co2_fraction": "ncsc-2026-process-carbonation-uptake-caco3",
        })
        for invalid in (
            {"co2_fraction": "0.440", "co2_fraction_factor_basis": ""},
            {"co2_fraction_factor_basis": "国家库：ncsc-2026-process-carbonates-use-caco3"},
        ):
            self.assertTrue(calculate(invalid).blocked)

    def test_smelting_and_desulfurization_use_both_verified_editions(self):
        phase_1 = datetime(2025, 12, 31, tzinfo=timezone.utc)
        base = {"carbonate_species": "CaCO3", "factor_factor_basis": "国家库"}
        reacted = base | {"mass": "100", "purity": "25"}
        conversion = {"purity_pct": "25", "conversion_pct": "100",
                      "conversion_pct_factor_basis": "实测：验收情景对应批次转化率"}
        cases = (
            ("gbt_32151_1_2015", "desulfurization", base | conversion | {"quantity": "100"}),
            ("gbt_32151_15_2023", "desulfurization",
             base | conversion | {"mass": "100", "flow_id": "验收情景脱硫批次"}),
            ("gbt_32151_42_2024", "carbonate", reacted),
            ("gbt_32151_43_2024", "carbonate", reacted),
            ("gbt_32151_44_2024", "carbonate", reacted),
        )
        for standard, table, row in cases:
            formal = FormalAccountingUseCase(EnterpriseCalculator(standard), InMemoryRecordRepository())
            for year, timestamp, identifier in (
                ("2025", phase_1, "ncsc-2025-historical-process-bf1969ab5b48acfd"),
                ("2026", DATE, "ncsc-2026-process-carbonates-use-caco3"),
            ):
                with self.subTest(standard=standard, year=year):
                    base_header = {"year": year, "scope_confirmed": True}
                    value = EnterpriseInput.make(standard, "test.industry-carbonate", base_header, {table: [row]})
                    result = formal.calculate(value, calculated_at=timestamp)
                    self.assertTrue(result.successful, result.problems)
                    self.assertEqual(result.result.total_amount, Decimal("11"))
                    entries = json.loads(result.evidence.provenance_snapshot_json)["parameters"]
                    adopted, = [entry for entry in entries if entry.get("verification_id")]
                    self.assertEqual((adopted["verification_id"], adopted["role"]), (identifier, f"{table}.factor"))

    def test_lead_smelting_dolomite_does_not_borrow_the_pure_carbonate_rate(self):
        standard = "gbt_32151_43_2024"
        rows = {"carbonate": [{
            "mass": "100", "purity": "25", "carbonate_species": "CaMg(CO3)2",
            "factor_factor_basis": "国家库：ncsc-2026-process-carbonates-use-dolomite",
        }]}
        header = {"year": "2026", "scope_confirmed": True}
        records = InMemoryRecordRepository()
        formal = FormalAccountingUseCase(EnterpriseCalculator(standard), records)
        result = formal.calculate(EnterpriseInput.make(standard, "test.lead-dolomite", header, rows), calculated_at=DATE)
        self.assertTrue(result.blocked)
        self.assertEqual(records.list_all(), ())

    def test_aluminium_pfc_fallback_requires_both_preferred_routes_to_be_unavailable(self):
        standard = "gbt_32151_4_2026"
        calculator = EnterpriseCalculator(standard)
        records = InMemoryRecordRepository()
        formal = FormalAccountingUseCase(calculator, records)
        header = {"year": "2026", "scope_confirmed": True, "ccus": "无"}
        row = {
            "aluminium_t": "100", "anode_per_t": "0.4", "sulfur_pct": "1.5", "ash_pct": "1",
            "cf4_gwp": "7380", "c2f6_gwp": "12400",
            "cf4_kg_per_t_factor_basis": "国家库", "c2f6_kg_per_t_factor_basis": "国家库",
            "pfc_measurement_available": "否", "pfc_slope_available": "否",
            "pfc_fallback_reason": "验收情景槽系检测和斜率资料审查记录 PFC-1",
        }

        def calculate(changes, at=DATE):
            value = EnterpriseInput.make(standard, "test.aluminium-pfc", header, {"electrolysis_measured": [row | changes]})
            return formal.calculate(value, calculated_at=at)

        for changes in (
            {"pfc_measurement_available": "是"}, {"pfc_slope_available": "是"},
            {"pfc_measurement_available": ""}, {"pfc_fallback_reason": ""},
            {"c2f6_kg_per_t_factor_basis": "国家库：ncsc-2026-process-aluminium-anode-effect-cf4"},
        ):
            self.assertTrue(calculate(changes).blocked)
        self.assertTrue(calculate({}, at=datetime(2026, 2, 28, 15, 59, tzinfo=timezone.utc)).blocked)
        self.assertEqual(records.list_all(), ())

        outcome = calculate({})
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("159.124"))
        parameters = json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
        adopted = {entry["subject"]: entry for entry in parameters if entry.get("verification_id")}
        self.assertEqual({"CF4": "0.0200", "C2F6": "0.0011"},
                         {gas: item["original_value"] for gas, item in adopted.items()})
        self.assertEqual({"CF4": "kgCF₄/t-Al", "C2F6": "kgC₂F₆/t-Al"},
                         {gas: item["original_unit"] for gas, item in adopted.items()})
        self.assertTrue(all(item["factor_evidence"] == row["pfc_fallback_reason"] for item in adopted.values()))

        measured = calculate({
            "pfc_measurement_available": "是", "pfc_slope_available": "是", "pfc_fallback_reason": "",
            "cf4_kg_per_t": "0.019", "c2f6_kg_per_t": "0.001",
            "cf4_kg_per_t_factor_basis": "实测：验收情景企业气体测定报告 PFC-2",
            "c2f6_kg_per_t_factor_basis": "实测：验收情景企业气体测定报告 PFC-2",
        })
        self.assertTrue(measured.successful, measured.problems)
        self.assertEqual(len(records.list_all()), 2)

    def test_metals_and_coking_carbonates_preserve_actual_quantity_and_purity(self):
        header = {"year": "2026", "scope_confirmed": True}
        basis = {"factor_factor_basis": "国家库", "carbonate_species": "CaCO3"}
        cases = (
            ("gbt_32151_4_2026", "carbonate", {"ccus": "无"}, {
                "quantity": "25", "carbonate_mass_basis": "已折纯组分净用量",
                "carbonate_basis_evidence": "验收情景组分检测及折纯记录 A-1",
            }, "11", {"carbonate_mass_basis": "整批原料用量"}),
            ("gbt_32151_5_2026", "flux_stock", {"electrode_overlap": "无"}, {
                "purchased": "100", "opening": "10", "closing": "20", "other": "5", "sold": "5",
                "purity_pct": "80", "flux_material": "石灰石",
            }, "28.16", {"flux_material": "白云石"}),
            ("gbt_32151_13_2023", "desulfurization", {}, {
                "quantity": "100", "purity_pct": "25", "conversion_pct": "100",
                "conversion_pct_factor_basis": "实测：验收情景对应脱硫批次",
            }, "11", {"carbonate_species": "Ca(Fe,Mg,Mn)(CO3)2"}),
            ("gbt_32151_41_2024", "carbonate", {}, {"quantity": "100", "purity_pct": "25"},
             "11", {"carbonate_species": "CaMg(CO3)2"}),
        )
        for standard, table, context, row, expected, rejected in cases:
            with self.subTest(standard=standard):
                calculator = EnterpriseCalculator(standard)
                accepted = EnterpriseInput.make(standard, "test.carbonate-new", header | context, {table: [basis | row]})
                outcome = calculator.calculate(accepted, calculated_at=DATE)
                self.assertTrue(outcome.successful, outcome.problems)
                self.assertEqual(outcome.result.total_amount, Decimal(expected))
                bad = EnterpriseInput.make(standard, "test.carbonate-wrong", header | context,
                                           {table: [basis | row | rejected]})
                self.assertTrue(calculator.calculate(bad, calculated_at=DATE).blocked)

    def test_fluorinated_products_require_exact_gas_and_sf6_purification_evidence(self):
        standard = "gbt_32151_17_2023"
        calculator = EnterpriseCalculator(standard)
        header = {"year": "2026", "scope_confirmed": True}
        row = {"production": "10", "emission_pct_factor_basis": "国家库",
               "fluorinated_process_evidence": "验收情景生产工艺及产品分批记录 F-4"}

        def calculate(changes, timestamp=DATE):
            value = EnterpriseInput.make(standard, "test.fluorinated-product", header | {"year": str(timestamp.year)},
                                         {"f_product": [row | changes]})
            return calculator.calculate(value, calculated_at=timestamp)

        sf6 = {"fluorinated_product": "SF₆", "gwp": "23900",
               "sf6_high_purity_process": "否", "sf6_purity_pct": "99.9"}
        cases = (
            ({"fluorinated_product": "HFC-134a", "gwp": "1300"}, "65.0", "hfcs"),
            ({"fluorinated_product": "CF₄", "gwp": "6500"}, "325.0", "pfcs"),
            (sf6, "478.0", "sf6"),
        )
        for parameters, expected, group in cases:
            with self.subTest(product=parameters["fluorinated_product"]):
                outcome = calculate(parameters)
                self.assertTrue(outcome.successful, outcome.problems)
                self.assertEqual(outcome.result.total_amount, Decimal(expected))
                provenance = json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
                adopted, = [entry for entry in provenance if entry.get("verification_id")]
                self.assertEqual(adopted["verification_id"], f"ncsc-2026-process-fluorinated-products-{group}-fugitive")
        for rejected in (
            {"sf6_purity_pct": "99.999"}, {"sf6_high_purity_process": "是"}, {"sf6_purity_pct": ""},
            {"fluorinated_process_evidence": ""}, {"fluorinated_product": "HFC-23"},
            {"fluorinated_product": "NF3"}, {"fluorinated_product": "HFCs"},
            {"emission_pct_factor_basis": "国家库：ncsc-2026-process-fluorinated-products-pfcs-fugitive"},
        ):
            self.assertTrue(calculate(sf6 | rejected).blocked)
        self.assertTrue(calculate(cases[0][0] | {
            "emission_pct_factor_basis": "国家库：ncsc-2026-process-fluorinated-products-pfcs-fugitive",
        }).blocked)
        historical = calculate(cases[0][0], datetime(2025, 12, 31, tzinfo=timezone.utc))
        self.assertTrue(historical.successful, historical.problems)
        params = json.loads(historical.evidence.provenance_snapshot_json)["parameters"]
        self.assertTrue(any(item.get("verification_id") == "ncsc-2025-historical-process-f22bac8437043eff" for item in params))

    def test_fluorinated_enterprise_freezes_gas_specific_c4_gwp_and_blocks_other_values(self):
        standard = "gbt_32151_17_2023"
        records = InMemoryRecordRepository()
        use_case = FormalAccountingUseCase(EnterpriseCalculator(standard), records)
        row = {"production": "10", "emission_pct_factor_basis": "国家库", "fluorinated_product": "HFC-134a",
               "fluorinated_process_evidence": "验收情景生产工艺及产品分批记录 F-4"}

        def run(table, row):
            value = EnterpriseInput.make(standard, "test.fluorinated-c4", {"year": "2026", "scope_confirmed": True},
                                         {table: [row]})
            return use_case.calculate(value, calculated_at=DATE)

        for entered in ("6630", "1", "1300.0000000001"):
            wrong = run("f_product", row | {"gwp": entered})
            self.assertTrue(wrong.blocked)
            self.assertIn("表 C.4", wrong.problems[0].message)
        self.assertEqual(records.list_all(), ())
        for entered in ("1300.0", ""):
            correct = run("f_product", row | {"gwp": entered})
            self.assertTrue(correct.successful, correct.problems)
            self.assertEqual(correct.result.total_amount, Decimal(65))
            self.assertTrue(correct.record.algorithm_version.endswith("-NCSC2"))
            source, = [item for item in json.loads(correct.evidence.provenance_snapshot_json)["parameters"]
                       if item.get("role") == "f_product.gwp"]
            self.assertEqual((source["subject"], source["assessment"], source["value"], source["selection_method"]),
                             ("HFC-134a", "IPCC-SAR", "1300", "STANDARD_REQUIRED"))
        measured = run("f_product", {"production": "10", "emission_pct": ".5", "fluorinated_product": "NF₃",
                                      "emission_pct_factor_basis": "实测：验收情景批次检测资料"})
        self.assertTrue(measured.successful, measured.problems)
        self.assertEqual(measured.result.total_amount, Decimal(860))
        params = json.loads(measured.evidence.provenance_snapshot_json)["parameters"]
        self.assertTrue(any(item.get("role") == "f_product.gwp" and item["assessment"] == "IPCC-AR4" for item in params))
        hfc23 = run("hfc23_process", {"generated": "10", "recovered": "2", "destroyed": "7"})
        self.assertTrue(hfc23.successful, hfc23.problems)
        self.assertEqual(hfc23.result.total_amount, Decimal("11704.4"))
        self.assertEqual(len(records.list_all()), 4)

    def test_first_edition_conflict_blocks_generic_industrial_use_without_affecting_2026(self):
        standard = "gbt_32151_35_2025"
        header = {"year": "2025", "scope_confirmed": True}
        row = {"mass": "100", "fraction": "25", "decomposed": "80", "carbonate_species": "MgCO3",
               "factor_factor_basis": "国家库"}
        value = EnterpriseInput.make(standard, "test.historical-industry-conflict", header, {"carbonate": [row]})
        records = InMemoryRecordRepository()
        formal = FormalAccountingUseCase(EnterpriseCalculator(standard), records)
        self.assertTrue(formal.calculate(value, calculated_at=datetime(2025, 12, 31, tzinfo=timezone.utc)).blocked)
        self.assertEqual(records.list_all(), ())
        latest = formal.calculate(value, calculated_at=DATE)
        self.assertTrue(latest.successful, latest.problems)
        self.assertEqual(latest.result.total_amount, Decimal("10.44"))
        old_selection = row | {
            "factor_factor_basis": "国家库：ncsc-2025-historical-process-904d969d48bca974",
        }
        reopened = EnterpriseInput.make(standard, "test.historical-explicit", header, {"carbonate": [old_selection]})
        self.assertTrue(formal.calculate(reopened, calculated_at=DATE).blocked)
        self.assertEqual(len(records.list_all()), 1)

    def test_first_edition_carbonation_scope_remains_independent_of_material_use(self):
        standard = "gbt_32151_28_2024"
        header = {"year": "2025", "scope_confirmed": True}
        inputs = {
            "carbonate_decomposition": [{
                "quantity": "100", "purity": "25", "decomposition": "80", "carbonate_species": "MgCO3",
                "co2_fraction_factor_basis": "国家库", "decomposition_factor_basis": "实测：验收情景分解率资料",
            }],
            "carbonation": [{
                "quantity": "10", "purity": "25", "carbonate_species": "MgCO3", "co2_fraction_factor_basis": "国家库",
            }],
        }
        value = EnterpriseInput.make(standard, "test.historical-carbonation", header, inputs)
        outcome = EnterpriseCalculator(standard).calculate(value, calculated_at=datetime(2025, 12, 31, tzinfo=timezone.utc))
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("9.135"))
        entries = json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
        adopted, = [entry for entry in entries if entry.get("role") == "carbonation.co2_fraction"]
        self.assertEqual(adopted["verification_id"], "ncsc-2025-historical-process-c9b7d62e8b90df66")
        released, = [entry for entry in entries if entry.get("role") == "carbonate_decomposition.co2_fraction"]
        self.assertTrue(released["verification_id"].startswith("ncsc-2025-industry-"))
        self.assertIn("采矿企业", released["location"])

    def test_first_edition_retains_an_independently_verified_chemical_scope(self):
        header = HEADER | {"year": "2025"}
        row = CARBONATE | {"carbonate_species": "MgCO3"}
        old = datetime(2025, 12, 31, tzinfo=timezone.utc)
        value = EnterpriseInput.make(CHEMICAL, "test.historical-chemical-scope", header, {"carbonate": [row]})
        outcome = self.formal.calculate(value, calculated_at=old)
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("4.176"))
        entries = json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
        adopted, = [entry for entry in entries if entry.get("verification_id")]
        self.assertTrue(adopted["verification_id"].startswith("ncsc-2025-industry-"))
        self.assertIn("化工生产企业", adopted["location"])
        self.assertEqual(adopted["source_edition_year"], 2025)

    def test_first_edition_process_factor_uses_its_own_date_and_freezes_record(self):
        current_id = "ncsc-2026-process-carbonates-use-caco3"
        first_id = "ncsc-2025-historical-process-bf1969ab5b48acfd"
        old_header = HEADER | {"year": "2024"}
        before_first = datetime(2025, 1, 9, 15, 59, tzinfo=timezone.utc)
        historical = datetime(2025, 1, 9, 16, 0, tzinfo=timezone.utc)
        latest = datetime(2026, 2, 28, 16, 0, tzinfo=timezone.utc)

        def calculate(at, selected=None):
            row = CARBONATE | {"factor_factor_basis": f"国家库：{selected}" if selected else "国家库"}
            canonical = EnterpriseInput.make(CHEMICAL, "test.historical-process", old_header, {"carbonate": [row]})
            return self.formal.calculate(canonical, calculated_at=at)

        self.assertTrue(calculate(before_first).blocked)
        self.assertTrue(calculate(historical, current_id).blocked)
        self.assertEqual(self.records.list_all(), ())
        old = calculate(historical, first_id)
        self.assertTrue(old.successful, old.problems)
        before, = self.records.list_all()
        new = calculate(latest)
        self.assertTrue(new.successful, new.problems)
        self.assertEqual((old.result.total_amount, new.result.total_amount), (Decimal("3.52"), Decimal("3.52")))
        for result, wanted_id, edition, original_value, unit in (
            (old, first_id, 2025, "0.44", "tCO₂/t碳酸盐"),
            (new, current_id, 2026, "0.440", "tCO₂/t carbonate"),
        ):
            parameters = json.loads(result.evidence.provenance_snapshot_json)["parameters"]
            adopted, = [entry for entry in parameters if entry.get("verification_id")]
            self.assertEqual((adopted["verification_id"], adopted["source_edition_year"]), (wanted_id, edition))
            self.assertEqual((adopted["original_value"], adopted["original_unit"]), (original_value, unit))
            self.assertIsNone(adopted["publication_date"])
        self.assertTrue(calculate(latest, first_id).blocked)
        self.assertEqual(len(self.records.list_all()), 2)
        self.assertIn(before, self.records.list_all())

    def test_monthly_coal_annual_oxidation_requires_evidence_but_keeps_ash_calculation(self):
        standard = "gbt_32151_1_2015"
        calculator = EnterpriseCalculator(standard)
        header = {"year": "2026", "scope_confirmed": True}
        months = [{"month": "1", "quantity": "100", "ncv": "20", "element_pct": "40"}]

        def calculate(oxidation):
            canonical = EnterpriseInput.make(standard, "test.annual-coal-oxidation", header, {
                "measured_coal": [oxidation], "coal_months": months,
            })
            return calculator.calculate(canonical, calculated_at=DATE)

        self.assertTrue(calculate({"oxidation_pct": "75"}).blocked)
        entered = calculate({"oxidation_pct": "75", "oxidation_pct_factor_basis": "实测：验收情景测定报告 C-5"})
        self.assertTrue(entered.successful, entered.problems)
        computed = calculate({"slag_t": "2", "slag_pct": "10", "fly_ash_t": "3", "fly_ash_pct": "10",
                              "collection_pct": "100"})
        self.assertTrue(computed.successful, computed.problems)

    def test_crops_adopt_volatilized_nitrogen_factor_without_using_it_for_leaching(self):
        standard = "gbt_32151_23_2024"
        table = "fertilizer__mineral"
        header = sector_header(standard, table) | {"contracted_operations_reviewed": "是"}
        verified = "国家库：氮挥发沉降"
        row = {
            "activity_id": "验收情景矿质肥料", "mass": "28", "nitrogen_pct": "100",
            "direct_factor": "0.009", "direct_factor_factor_basis": "实测：验收情景氮转化测定",
            "volatile_pct": "10", "volatile_factor_factor_basis": verified,
            "leached_pct": "0", "leached_factor": "0.02", "leached_factor_factor_basis": "实测：验收情景径流测定",
        }

        def calculate(changes):
            value = EnterpriseInput.make(standard, "test.crop-volatile-n", header, {table: [row | changes]})
            return EnterpriseCalculator(standard).calculate(value, calculated_at=DATE)

        outcome = calculate({})
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, Decimal("131.12"))
        entries = json.loads(outcome.evidence.provenance_snapshot_json)["parameters"]
        factor, = [entry for entry in entries if entry.get("verification_id")]
        self.assertEqual(factor["original_unit"], "kgN₂O-N/(kgNH₃-N+NOx-N)")
        self.assertTrue(calculate({"leached_factor_factor_basis": verified}).blocked)
