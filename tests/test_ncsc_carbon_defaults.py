"""Exercise the carbon and offline national-library transition with test-only values."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from io import BytesIO
import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from openpyxl import load_workbook

from packages.application.carbon_accounting import CarbonAccountingPreviewUseCase, CarbonAccountingUseCase, create_g06_parameter_resolver
from packages.application.carbon_material_input_codec import decode_canonical_input, encode_canonical_input
from packages.application.catalog_queries import CatalogQueryService
from packages.application.reporting import build_saved_record_report
from packages.core.models import AccountingPeriod, PeriodType
from packages.core.parameter_resolution import ElectricityConsumptionDetail
from packages.excel.appendix_b import AppendixBImportContext, AppendixBWorkbookImporter
from packages.excel.templates import ExcelTemplateService
from packages.persistence import InMemoryRecordRepository, SQLiteCatalogRepository, build_catalog_database
from packages.standards.carbon_material import (
    CalcinationInput, CarbonMaterialCalculator, ElectricityAcquisitionMode, ElectricityAttribute,
    ElectricityOutputLine, EmissionSourceState, EmissionSourceStatus,
    ParameterValue, SOURCE_CALCINATION, SOURCE_EXPORTED_ELECTRICITY, SOURCE_PURCHASED_ELECTRICITY, STANDARD_ID,
)
from packages.standards.catalog import EmptyCatalogRepository
from packages.standards.national_default_factors import _load_asset, asset_digest, national_factor_reference_view, resolve_national_default
from packages.persistence.records_repository import _encode, _parameter_snapshot
from tests.test_b1_fuel_lifecycle import PERIOD, fuel_input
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

    def test_exact_dates_direction_region_and_dimensional_mapping(self):
        asset = test_data(
            [{"role": "electricity.factor", "subject_id": "常规电力", "direction": "purchase",
              "region": "宁夏", "unit": "tCO2/MWh"}],
            value="0.5029", unit="kgCO2/kWh",
        )
        parsed = _load_asset(json.dumps(asset))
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
            _load_asset(json.dumps(asset))

    def test_verified_source_entry_without_applicability_binding_cannot_supply_a_default(self):
        artifact = test_data([], value="0.438", unit="tCO₂/GJ")
        with patch("packages.standards.national_default_factors._bindings", return_value=_load_asset(json.dumps(artifact))):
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
        parsed = _load_asset(json.dumps(asset))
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
        parsed = _load_asset(json.dumps(artifact))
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
            with patch("packages.standards.national_default_factors._bindings", return_value=_load_asset(json.dumps(asset))):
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
        parsed = _load_asset(json.dumps(asset))
        with patch("packages.standards.national_default_factors._bindings", return_value=parsed):
            outcome = self.formal.calculate(base)
            self.assertTrue(outcome.successful, outcome.problems)
            process_line = next(item for item in outcome.result.lines if item.emission_source_id == SOURCE_CALCINATION)
            self.assertEqual(process_line.amount, Decimal(".09625"))
            self.assertTrue(self.formal.calculate(reopened).blocked)
        self.assertEqual(len(self.records.list_all()), 1)
