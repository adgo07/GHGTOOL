"""Exercise the carbon and offline national-library transition with test-only values."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal
from io import BytesIO
import json
from pathlib import Path
import tempfile
from threading import Event
from unittest import TestCase
from unittest.mock import patch

from openpyxl import load_workbook

from packages.application.carbon_accounting import CarbonAccountingPreviewUseCase, CarbonAccountingUseCase, create_g06_parameter_resolver
from packages.application.carbon_material_input_codec import decode_canonical_input, encode_canonical_input
from packages.application.catalog_queries import CatalogQueryService
from packages.application.reporting import build_saved_record_report
from packages.core.models import AccountingPeriod, PeriodType
from packages.core.parameter_resolution import ElectricityConsumptionDetail, UserProvidedParameterValue
from packages.excel.appendix_b import AppendixBImportContext, AppendixBWorkbookImporter
from packages.excel.templates import ExcelTemplateService
from packages.persistence import InMemoryRecordRepository, SQLiteCatalogRepository, build_catalog_database
from packages.standards.carbon_material import (
    CalcinationInput, CarbonMaterialCalculator, CarbonReportingData, ElectricityAcquisitionMode, ElectricityAttribute,
    ElectricityOutputLine, EmissionSourceState, EmissionSourceStatus, HeatFactorMode,
    MeasuredFactorEvidence, ParameterValue, SOURCE_CALCINATION, SOURCE_EXPORTED_ELECTRICITY, SOURCE_FUEL,
    SOURCE_PURCHASED_ELECTRICITY, SOURCE_PURCHASED_HEAT, STANDARD_ID,
)
from packages.standards.catalog import EmptyCatalogRepository
from packages.standards.national_default_factors import asset_digest, national_factor_reference_view, resolve_national_default
from tests.national_factor_fixture import load_test_asset
from packages.persistence.records_repository import _encode, _parameter_snapshot
from tests.test_b1_fuel_lifecycle import PERIOD, fuel_input, parameter
from tests.test_b_heat_runtime import heat, input_with


def test_data(bindings, *, value=".240", unit="tCO2/GJ"):
    return {
        "asset_version": "test-only",
        "entries": [{
            "verification_id": "verification.test", "factor_id": "factor.test",
            "value": value, "unit": unit, "source_id": "source.test", "source_version": "test.version",
            "source_url": "https://example.invalid/factor/test", "source_location": "测试条目",
            "factor_year": 2023, "applicability": "测试适用性",
        }],
        "bindings": [{
            "verification_id": "verification.test", "standard_id": STANDARD_ID,
            "valid_from": "2025-01-01", "valid_to": "2025-12-31", "region": None,
            "applicability_evidence": "测试所设适用期与方向",
            "value": value, "unit": unit, **binding,
        } for binding in bindings],
    }


class NationalCarbonDefaultTests(TestCase):
    def setUp(self):
        self.records = InMemoryRecordRepository()
        resolver = create_g06_parameter_resolver(EmptyCatalogRepository())
        self.formal = CarbonAccountingUseCase(CarbonMaterialCalculator(parameter_resolver=resolver), self.records)

    def test_formal_factor_evidence_keeps_its_source_scope(self):
        heat_line = heat(factor_mode=HeatFactorMode.MEASURED,
                         factor=parameter("heat.measured", "0.24", "tCO2/GJ"))
        base = replace(input_with(heat_line), period=PERIOD)
        fuel = base.fuel_inputs[0]
        fuel = replace(fuel, carbon_content=replace(fuel.carbon_content,
                                                   evidence_ref_ids=("evidence.fuel.carbon",)))
        detail = ElectricityConsumptionDetail(
            "electricity.test", base.enterprise_id, STANDARD_ID, PERIOD, "15", "MWh",
            ElectricityAcquisitionMode.PURCHASED, ElectricityAttribute.ORDINARY,
            factor_override=UserProvidedParameterValue("0.41", "tCO₂/MWh"),
        )
        value = replace(
            base, fuel_inputs=(fuel,), electricity_details=(detail,),
            source_states=(*base.source_states, EmissionSourceState(
                SOURCE_PURCHASED_ELECTRICITY, EmissionSourceStatus.INVOLVED,
            )),
            reporting_data=CarbonReportingData(measured_factor_evidence=(
                MeasuredFactorEvidence("evidence.fuel", "燃料", (SOURCE_FUEL,), source_reference="燃料报告"),
                MeasuredFactorEvidence("evidence.fuel.carbon", "燃料含碳量", source_reference="独立含碳量报告"),
                MeasuredFactorEvidence("evidence.heat", "供热", (SOURCE_PURCHASED_HEAT,), source_reference="供热报告"),
                MeasuredFactorEvidence("evidence.power", "购电", (SOURCE_PURCHASED_ELECTRICITY,), source_reference="供电报告"),
            )),
        )
        with tempfile.TemporaryDirectory() as directory:
            catalog = SQLiteCatalogRepository(build_catalog_database(output_path=Path(directory) / "catalog.sqlite"))
            calculator = CarbonMaterialCalculator(parameter_resolver=create_g06_parameter_resolver(catalog))
            formal = CarbonAccountingUseCase(calculator, self.records)
            outcome = formal.calculate(value, calculated_at=datetime(2026, 12, 1, tzinfo=timezone.utc))
        self.assertTrue(outcome.successful, outcome.problems)
        record = self.records.get(outcome.record.record_id)
        electricity_snapshot = next(item for item in record.parameter_snapshots if item.detail_id == detail.detail_id)
        self.assertEqual(electricity_snapshot.evidence_ref_ids, ("evidence.power",))
        self.assertEqual(electricity_snapshot.value_used, Decimal("0.41"))
        evidence_by_parameter = {
            item.parameter_id: item.evidence_ref_ids for item in record.parameter_snapshots if item is not electricity_snapshot
        }
        self.assertEqual(evidence_by_parameter, {
            "carbon": ("evidence.fuel.carbon",),
            "oxidation": ("evidence.fuel",),
            "lhv": ("evidence.fuel",),
            "heat.measured": ("evidence.heat",),
        })
        source_amounts = {item.emission_source_id: item.amount for item in outcome.result.lines}
        self.assertEqual(source_amounts[SOURCE_FUEL], Decimal("8.624000000000000000000000000000000000001"))
        self.assertEqual(source_amounts[SOURCE_PURCHASED_HEAT], Decimal("0.672"))
        self.assertEqual(source_amounts[SOURCE_PURCHASED_ELECTRICITY], Decimal("6.15"))
        self.assertEqual(record.calculation_result.total_amount, Decimal("15.446"))

    def test_shared_preview_keeps_concurrent_rule_evidence_independent(self):
        calculator = self.formal.calculator
        preview = CarbonAccountingPreviewUseCase(calculator)
        calculated_at = datetime(2026, 12, 1, tzinfo=timezone.utc)
        base = fuel_input()
        purchased = replace(base, electricity_details=(ElectricityConsumptionDetail(
            "electricity.concurrent", base.enterprise_id, STANDARD_ID, PERIOD, "15", "MWh",
            ElectricityAcquisitionMode.PURCHASED, ElectricityAttribute.ORDINARY,
        ),), source_states=(*base.source_states, EmissionSourceState(
            SOURCE_PURCHASED_ELECTRICITY, EmissionSourceStatus.INVOLVED,
        )))
        expected = preview.calculate(purchased, calculated_at=calculated_at)
        self.assertTrue(expected.evidence.effective_rule_ids)
        entered, resume = Event(), Event()
        rule_snapshot = calculator._effective_rule_snapshot

        def pause_first_snapshot():
            if not entered.is_set():
                entered.set()
                if not resume.wait(timeout=5):
                    self.fail("Timed out waiting for the second calculation")
            return rule_snapshot()

        with patch.object(calculator, "_effective_rule_snapshot", side_effect=pause_first_snapshot):
            with ThreadPoolExecutor(max_workers=1) as worker:
                first = worker.submit(preview.calculate, purchased, calculated_at=calculated_at)
                try:
                    self.assertTrue(entered.wait(timeout=5))
                    second = preview.calculate(base, calculated_at=calculated_at)
                finally:
                    resume.set()
                overlapping = first.result(timeout=5)

        self.assertEqual(second.evidence.effective_rule_ids, ())
        self.assertEqual(overlapping.evidence, expected.evidence)

    def test_purchased_electricity_requires_same_enterprise_and_period(self):
        base = fuel_input()
        electricity = ElectricityConsumptionDetail(
            "power.second", base.enterprise_id, STANDARD_ID, PERIOD, "15", "MWh",
            ElectricityAcquisitionMode.PURCHASED, ElectricityAttribute.ORDINARY,
            factor_override=UserProvidedParameterValue("0.41", "tCO₂/MWh"),
        )
        first = replace(electricity, detail_id="power.first", electricity_amount=Decimal("0"))
        value = replace(base, electricity_details=(first, electricity), source_states=(
            *base.source_states, EmissionSourceState(SOURCE_PURCHASED_ELECTRICITY, EmissionSourceStatus.INVOLVED),
        ))
        different_period = AccountingPeriod(PeriodType.ANNUAL, date(2026, 1, 1), date(2026, 12, 31))
        preview = CarbonAccountingPreviewUseCase(self.formal.calculator)
        calculated_at = datetime(2026, 12, 2, tzinfo=timezone.utc)
        for detail, mismatch in (
            (replace(electricity, enterprise_id="enterprise.other"), "主体"),
            (replace(electricity, accounting_period=different_period), "期间"),
            (replace(electricity, enterprise_id="enterprise.other", accounting_period=different_period), "主体、期间"),
        ):
            with self.subTest(mismatch=mismatch):
                draft = replace(value, electricity_details=(first, detail))
                reopened = decode_canonical_input(encode_canonical_input(draft))
                self.assertEqual(reopened, draft)
                with patch.object(self.formal.calculator.parameter_resolver, "resolve_electricity_details") as resolve:
                    for use_case in (preview, self.formal):
                        rejected = use_case.calculate(reopened, calculated_at=calculated_at)
                        self.assertTrue(rejected.blocked)
                        self.assertIsNone(rejected.result)
                        self.assertIsNone(rejected.record)
                        problem, = rejected.problems
                        self.assertEqual(problem.code, "CAR-VAL-PURCHASED-ELECTRICITY-SCOPE")
                        self.assertEqual(problem.field_id, "power.second")
                        self.assertIn(f"第 2 条购电明细的核算{mismatch}", problem.message)
                    resolve.assert_not_called()
                self.assertEqual(self.records.list_all(), ())

        with tempfile.TemporaryDirectory() as directory:
            catalog = SQLiteCatalogRepository(build_catalog_database(output_path=Path(directory) / "catalog.sqlite"))
            calculator = CarbonMaterialCalculator(parameter_resolver=create_g06_parameter_resolver(catalog))
            accepted = CarbonAccountingUseCase(calculator, self.records).calculate(value, calculated_at=calculated_at)
        self.assertTrue(accepted.successful, accepted.problems)
        self.assertEqual(accepted.result.total_amount, Decimal("14.774"))
        self.assertEqual(len(self.records.list_all()), 1)

    def test_exact_dates_direction_region_and_dimensional_mapping(self):
        asset = test_data(
            [{"role": "electricity.factor", "subject_id": "常规电力", "direction": "purchase",
              "region": "宁夏", "unit": "tCO2/MWh"}],
            value="0.5029", unit="kgCO2/kWh",
        )
        parsed = load_test_asset(json.dumps(asset))
        with patch("packages.standards.national_default_factors._bindings", return_value=parsed):
            get = lambda period=PERIOD, **scope: resolve_national_default(
                STANDARD_ID, "electricity.factor", "常规电力", period, **scope,
            )
            factor = get(region="宁夏", direction="purchase")
            self.assertEqual((factor.value, factor.original_unit, factor.factor_year),
                             (Decimal("0.5029"), "kgCO2/kWh", 2023))
            self.assertIsNone(get(region="宁夏", direction="export"))
            self.assertIsNone(get(region="全国", direction="purchase"))
            self.assertIsNone(get(region="宁夏", direction="purchase", verification_id="old"))
            self.assertIsNone(get(
                AccountingPeriod(PeriodType.CUSTOM, date(2024, 12, 31), date(2025, 12, 31)),
                region="宁夏", direction="purchase",
            ))
        asset["bindings"][0]["unit"] = "tCO2/t"
        with self.assertRaisesRegex(ValueError, "分母"):
            load_test_asset(json.dumps(asset))

    def test_verified_source_entry_without_applicability_binding_cannot_supply_a_default(self):
        artifact = test_data([], value="0.438", unit="tCO₂/GJ")
        with patch("packages.standards.national_default_factors._bindings", return_value=load_test_asset(json.dumps(artifact))):
            factor = resolve_national_default(
                STANDARD_ID, "heat.factor", "purchased_heat", PERIOD, direction="purchase",
                verification_id="verification.test",
            )
        self.assertIsNone(factor)

    def test_verified_combustion_rows_match_independent_source_transcript(self):
        root = Path(__file__).resolve().parents[1]
        evidence = root / "docs/governance/NCSC_2026_OTHER_FOSSIL_COMBUSTION_EVIDENCE.md"
        _, coal, oil_co2, oil_ch4 = evidence.read_text(encoding="utf-8").split("\n## ", 3)
        industries = ("能源工业", "制造业和建筑业", "商业、机构", "住宅、农林牧渔")
        scope = {
            ("煤炭", "甲烷", industry): "kgCH₄/TJ" for industry in industries
        } | {("煤炭", "氧化亚氮"): "kgN₂O/TJ", ("石油", "二氧化碳"): "tCO₂/TJ"} | {
            ("石油", "甲烷", "固定源燃烧", industry): "kgCH₄/TJ" for industry in industries[:3]
        }
        scopes = tuple(scope)
        expected = {}
        for section, columns in ((coal, scopes[:5]), (oil_co2, scopes[5:6]), (oil_ch4, scopes[6:])):
            for line in section.splitlines():
                if not line.startswith("| "):
                    continue
                fuel, *values = (cell.strip() for cell in line.strip("|").split("|"))
                if not values[0].replace(".", "").isdigit():
                    continue
                for group, value in zip(columns, values, strict=True):
                    expected[(*group, fuel)] = (value, scope[group])
        self.assertEqual(len(expected), 108)

        actual = {}
        for entry, bound in national_factor_reference_view():
            location = entry.source_location.partition("。")[0].split("／")
            group = tuple(location[4:-2])
            if entry.source_version != "NCSC-2026" or group not in scope:
                continue
            key = (*group, location[-2])
            self.assertNotIn(key, actual)
            self.assertIsNone(entry.factor_year)
            self.assertFalse(bound)
            self.assertIn("2006年IPCC清单指南", entry.source_location)
            self.assertIn("国家应对气候变化战略研究和国际合作中心摘录", entry.source_location)
            self.assertIn("变异系数显示 --", entry.applicability)
            actual[key] = (format(entry.original_value, "f"), entry.original_unit)
        self.assertEqual(actual, expected)

    def test_verified_heat_freezes_source_and_does_not_borrow_opposite_direction(self):
        asset = test_data([{"role": "heat.factor", "subject_id": "purchased_heat", "direction": "purchase"}])
        input_value = replace(input_with(heat()), period=PERIOD)
        parsed = load_test_asset(json.dumps(asset))
        with patch("packages.standards.national_default_factors._bindings", return_value=parsed):
            outcome = self.formal.calculate(input_value)
            self.assertTrue(outcome.successful, outcome.problems)
            snapshot = next(item for item in outcome.parameter_snapshots if item.factor_id == "factor.test")
            self.assertEqual((snapshot.value_used, snapshot.source_version, snapshot.factor_year, snapshot.factor_version),
                             (Decimal(".240"), "test.version", 2023, "verification.test"))
            evidence = snapshot.national_factor
            self.assertEqual(evidence.verification_id, "verification.test")
            self.assertEqual((evidence.entry_revision, evidence.binding_revision), (1, 1))
            self.assertEqual(evidence.asset_version, "test-only")
            self.assertEqual(evidence.asset_sha256, asset_digest(asset))
            self.assertTrue(evidence.binding_id)
            saved = _encode(snapshot)
            self.assertEqual(_parameter_snapshot(saved), snapshot)
            del saved["national_factor"]
            self.assertEqual(_parameter_snapshot(saved), replace(snapshot, national_factor=None))
            heat_line = next(item for item in outcome.result.lines if item.emission_source_id == "CAR-SRC-PURCHASED-HEAT-001")
            self.assertEqual(heat_line.amount, Decimal(".672"))
            exported = replace(input_value, purchased_heat=(), exported_heat=(heat(),), source_states=(
                input_value.source_states[0], EmissionSourceState("CAR-SRC-EXPORTED-HEAT-001", EmissionSourceStatus.INVOLVED),
            ))
            self.assertTrue(self.formal.calculate(exported).blocked)
        report = build_saved_record_report(self.records, outcome.record)
        with patch("packages.standards.national_default_factors._bindings", return_value={}):
            self.assertTrue(self.formal.calculate(input_value).blocked)
            self.assertEqual(build_saved_record_report(self.records, outcome.record), report)
        self.assertEqual(len(self.records.list_all()), 1)

    def test_purchase_binding_cannot_supply_exported_power(self):
        artifact = test_data([{
            "role": "electricity.factor.electricity_emission_factor_national",
            "subject_id": "purchased_electricity", "direction": "purchase",
        }], value=".412", unit="tCO2/MWh")
        base = fuel_input()
        purchased = replace(base, electricity_details=(ElectricityConsumptionDetail(
            "electricity.test", base.enterprise_id, STANDARD_ID, PERIOD, "15", "MWh",
            ElectricityAcquisitionMode.PURCHASED, ElectricityAttribute.ORDINARY,
        ),), source_states=(*base.source_states, EmissionSourceState(
            SOURCE_PURCHASED_ELECTRICITY, EmissionSourceStatus.INVOLVED,
        )))
        exported = replace(base, exported_electricity=(ElectricityOutputLine("export.test", "15"),),
                           source_states=(*base.source_states, EmissionSourceState(
                               SOURCE_EXPORTED_ELECTRICITY, EmissionSourceStatus.INVOLVED,
                           )))
        parsed = load_test_asset(json.dumps(artifact))
        with patch("packages.standards.national_default_factors._bindings", return_value=parsed):
            outcome = self.formal.calculate(purchased)
            self.assertTrue(outcome.successful, outcome.problems)
            power_line = next(item for item in outcome.result.lines if item.emission_source_id == SOURCE_PURCHASED_ELECTRICITY)
            self.assertEqual(power_line.amount, Decimal("6.180"))
            self.assertTrue(self.formal.calculate(exported).blocked)
        self.assertEqual(len(self.records.list_all()), 1)

    def test_excel_power_requires_explicit_other_source_and_freezes_confirmed_input(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repository = SQLiteCatalogRepository(build_catalog_database(output_path=root / "catalog.sqlite"))
            calculator = CarbonMaterialCalculator(parameter_resolver=create_g06_parameter_resolver(repository))
            preview = CarbonAccountingPreviewUseCase(calculator)
            importer = AppendixBWorkbookImporter(preview_use_case=preview, catalog_service=CatalogQueryService(repository))
            path = root / "power.xlsx"
            with BytesIO(ExcelTemplateService.default().read_bytes()) as template:
                workbook = load_workbook(template)
                try:
                    workbook["B.8"]["A3"] = "购入"
                    workbook["B.8"]["B3"] = "电网电力"
                    workbook["B.8"]["C3"] = 100
                    workbook["B.8"]["D3"] = Decimal(".843")
                    workbook.save(path)
                finally:
                    workbook.close()
            context = AppendixBImportContext(PERIOD, True, enterprise_name="独立电力测试")
            with patch("packages.standards.national_default_factors._bindings", return_value={}):
                blocked = importer.import_preview(path, context=context).units[0]
                self.assertFalse(blocked.can_calculate)
                self.assertIn(("EXB01_ELECTRICITY_SOURCE_RECONFIRM", "B.8!D3"),
                              {(error.code, error.location) for error in blocked.errors})
                self.assertIsNone(blocked.errors[-1].suggested_factor_id)
            asset = test_data([{
                "role": "electricity.factor.electricity_emission_factor_national",
                "subject_id": "purchased_electricity", "direction": "purchase",
            }], value=".843", unit="tCO2/MWh")
            with patch("packages.standards.national_default_factors._bindings", return_value=load_test_asset(json.dumps(asset))):
                for claim in (
                    context,
                    replace(context, factor_source_overrides={"B.8!D3"}),
                    replace(context, factor_library_confirmations={"B.8!D3": "old.factor"}),
                ):
                    blocked = importer.import_preview(path, context=claim).units[0]
                    self.assertFalse(blocked.can_calculate)
                    message, = [item for item in blocked.errors if item.code == "EXB01_ELECTRICITY_SOURCE_RECONFIRM"]
                    self.assertEqual(message.suggested_factor_id, "factor.test")
                selected = importer.import_preview(
                    path, context=replace(context, factor_library_confirmations={"B.8!D3": "factor.test"}),
                ).units[0]
                self.assertTrue(selected.can_calculate, selected.errors)
                confirmed = importer.import_preview(
                    path, context=replace(context, factor_source_overrides={"B.8!D3"},
                                          factor_source_references={"B.8!D3": "企业合成购电依据 X-08"}),
                ).units[0]
                self.assertTrue(confirmed.can_calculate, confirmed.errors)
                self.assertEqual(self.records.list_all(), ())
                formal_use_case = CarbonAccountingUseCase(calculator, self.records)
                adopted = formal_use_case.calculate(decode_canonical_input(encode_canonical_input(selected.input_value)))
                self.assertTrue(adopted.successful, adopted.problems)
                self.assertTrue(any(item.factor_id == "factor.test" for item in adopted.parameter_snapshots))
                restored = decode_canonical_input(encode_canonical_input(confirmed.input_value))
                formal = formal_use_case.calculate(restored)
                self.assertTrue(formal.successful, formal.problems)
                self.assertEqual(formal.result.total_amount, Decimal("84.3"))
                factor = next(item for item in formal.parameter_snapshots if item.value_used == Decimal(".843"))
                self.assertIsNone(factor.factor_id)
                self.assertIn("企业合成购电依据 X-08", factor.source_location or factor.selection_reason)

    def test_process_uses_current_binding_and_rejects_decoded_legacy_value(self):
        asset = test_data(
            [{"role": "process.k1", "subject_id": "calcination", "direction": None}],
            value=".350", unit="ratio",
        )
        process = CalcinationInput(gc="1", wfc="0", cc="0", ucc="0", du="0",
                                  wfc_c="0", wvar=".1", wvar_c="0")
        base = fuel_input()
        base = replace(base, calcination=process,
                       source_states=(*base.source_states, EmissionSourceState(SOURCE_CALCINATION, EmissionSourceStatus.INVOLVED)))
        legacy_process = replace(process, k1=ParameterValue(
            "car-par-k1", ".350", "ratio", factor_id="methane_conversion_factor_calcination_gbt32151_34_2024",
        ))
        legacy = replace(base, calcination=None, calcinations=(legacy_process,))
        reopened = decode_canonical_input(encode_canonical_input(legacy))
        parsed = load_test_asset(json.dumps(asset))
        with patch("packages.standards.national_default_factors._bindings", return_value=parsed):
            outcome = self.formal.calculate(base)
            self.assertTrue(outcome.successful, outcome.problems)
            process_line = next(item for item in outcome.result.lines if item.emission_source_id == SOURCE_CALCINATION)
            self.assertEqual(process_line.amount, Decimal(".09625"))
            self.assertTrue(self.formal.calculate(reopened).blocked)
        self.assertEqual(len(self.records.list_all()), 1)
