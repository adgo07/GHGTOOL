"""Exercise the production electricity asset against its independent publication evidence."""

from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
import tempfile
from unittest import TestCase

from packages.application.carbon_accounting import CarbonAccountingUseCase, create_g06_parameter_resolver
from packages.core.parameter_resolution import (
    ElectricityConsumptionDetail,
    NATIONAL_ELECTRICITY_PARAMETER_ID,
    NATIONAL_ELECTRICITY_EXCLUDING_MARKET_NONFOSSIL_PARAMETER_ID,
    NATIONAL_FOSSIL_ELECTRICITY_PARAMETER_ID,
    PROVINCIAL_ELECTRICITY_PARAMETER_ID,
    REGIONAL_ELECTRICITY_PARAMETER_ID,
)
from packages.persistence import InMemoryRecordRepository, SQLiteCatalogRepository, build_catalog_database
from packages.standards.carbon_material import (
    CarbonMaterialCalculator,
    ElectricityAcquisitionMode,
    ElectricityAttribute,
    ElectricityOutputLine,
    EmissionSourceState,
    EmissionSourceStatus,
    SOURCE_EXPORTED_ELECTRICITY,
    SOURCE_PURCHASED_ELECTRICITY,
    STANDARD_ID,
)
from packages.standards.catalog import EmptyCatalogRepository
from packages.standards.national_default_factors import (
    national_factor_reference_view,
    national_latest_unavailable,
    resolve_national_default,
)
from tests.test_b1_fuel_lifecycle import PERIOD, fuel_input


TABLE_PARAMETERS = (
    NATIONAL_ELECTRICITY_PARAMETER_ID,
    REGIONAL_ELECTRICITY_PARAMETER_ID,
    PROVINCIAL_ELECTRICITY_PARAMETER_ID,
    NATIONAL_ELECTRICITY_EXCLUDING_MARKET_NONFOSSIL_PARAMETER_ID,
    NATIONAL_FOSSIL_ELECTRICITY_PARAMETER_ID,
)
OLD_DATE = date(2025, 12, 30)
GAP_DATE = date(2025, 12, 31)
RELEASE_DATE = date(2026, 3, 1)


def power_default(parameter_id, *, as_of=RELEASE_DATE, region=None, direction="purchase", **identity):
    return resolve_national_default(
        STANDARD_ID, f"electricity.factor.{parameter_id}", "purchased_electricity", PERIOD,
        region=region, direction=direction, as_of=as_of, **identity,
    )


class VerifiedElectricityReleaseTests(TestCase):
    def test_three_data_years_agree_with_independent_publication_tables(self):
        evidence = Path(__file__).resolve().parents[1] / "docs/governance/NCSC_ELECTRICITY_CONSUMPTION_EVIDENCE.md"
        lines = [line for line in evidence.read_text(encoding="utf-8").splitlines() if line.startswith(tuple(
            f"| {table} |" for table in range(1, 6)
        ))]
        self.assertEqual(len(lines), 40)
        entries = [
            entry for entry, _ in national_factor_reference_view()
            if entry.factor_id.startswith(("ncsc-2025-elec-", "ncsc-2026-elec-"))
        ]
        self.assertEqual(len(entries), 120)
        for line in lines:
            table, place, *values = (part.strip() for part in line.strip("|").split("|"))
            parameter = TABLE_PARAMETERS[int(table) - 1]
            region = None if place == "全国" else place
            for year, value in zip((2021, 2022, 2023), values, strict=True):
                by_place = [
                    entry for entry in entries if entry.factor_year == year
                    and f"／{place}／" in entry.source_location
                    and f"附件表 {table} " in entry.applicability
                ]
                factor, = by_place
                self.assertEqual(str(factor.original_value), value)
                self.assertEqual(factor.original_unit, "kgCO₂/kWh")
                self.assertEqual(factor.edition_year, 2026 if year == 2023 else 2025)
                self.assertEqual(factor.checked_at, date(2026, 11, 30))
                if year == 2021:
                    continue
                selected_at = OLD_DATE if year == 2022 else RELEASE_DATE
                for direction in ("purchase", "export"):
                    adopted = power_default(parameter, as_of=selected_at, region=region, direction=direction)
                    self.assertEqual(adopted.factor_id, factor.factor_id)
                    self.assertEqual((adopted.value, adopted.unit), (Decimal(value), "tCO2/MWh"))

    def test_latest_gate_rejects_stale_id_and_wrong_dimensions(self):
        parameter = NATIONAL_ELECTRICITY_PARAMETER_ID
        old = power_default(parameter, as_of=OLD_DATE)
        self.assertEqual((old.factor_year, old.published_at, old.available_from),
                         (2022, date(2024, 12, 26), date(2025, 1, 10)))
        for day in (date(2025, 1, 9), GAP_DATE, date(2026, 2, 28)):
            with self.subTest(day=day):
                self.assertIsNone(power_default(parameter, as_of=day))
                self.assertTrue(national_latest_unavailable(
                    STANDARD_ID, f"electricity.factor.{parameter}", "purchased_electricity",
                    PERIOD, direction="purchase", as_of=day,
                ))
        latest = power_default(parameter)
        self.assertEqual((latest.factor_year, latest.published_at, latest.available_from, latest.verified_as_of),
                         (2023, GAP_DATE, RELEASE_DATE, RELEASE_DATE))
        self.assertIsNone(power_default(parameter, factor_id=old.factor_id))
        self.assertIsNone(power_default(parameter, verification_id=old.verification_id))
        self.assertIsNone(power_default(parameter, region="宁夏"))
        self.assertIsNone(power_default(REGIONAL_ELECTRICITY_PARAMETER_ID, region="宁夏"))
        self.assertIsNone(power_default(PROVINCIAL_ELECTRICITY_PARAMETER_ID, region="西北"))
        self.assertIsNone(power_default(parameter, direction="supply"))

    def test_formal_as_of_uses_china_local_day_and_keeps_prior_snapshot(self):
        repository = InMemoryRecordRepository()
        calculator = CarbonMaterialCalculator(parameter_resolver=create_g06_parameter_resolver(EmptyCatalogRepository()))
        formal = CarbonAccountingUseCase(calculator, repository)
        base = fuel_input()
        input_value = replace(
            base,
            electricity_details=(ElectricityConsumptionDetail(
                "electricity.buy", base.enterprise_id, STANDARD_ID, PERIOD, "100", "MWh",
                ElectricityAcquisitionMode.PURCHASED, ElectricityAttribute.ORDINARY, region="西北",
            ),),
            exported_electricity=(ElectricityOutputLine("electricity.sell", "25", region="宁夏"),),
            source_states=(*base.source_states,
                           EmissionSourceState(SOURCE_PURCHASED_ELECTRICITY, EmissionSourceStatus.INVOLVED),
                           EmissionSourceState(SOURCE_EXPORTED_ELECTRICITY, EmissionSourceStatus.INVOLVED)),
        )
        historical = formal.calculate(input_value, calculated_at=datetime(2025, 12, 30, tzinfo=timezone.utc))
        self.assertTrue(historical.successful, historical.problems)
        previous, = repository.list_all()
        before_release = datetime(2026, 2, 28, 15, 59, tzinfo=timezone.utc)
        gap = formal.calculate(input_value, calculated_at=before_release)
        self.assertTrue(gap.blocked)
        self.assertEqual(repository.list_all(), (previous,))
        latest = formal.calculate(input_value, calculated_at=before_release.replace(hour=16, minute=0))
        self.assertTrue(latest.successful, latest.problems)
        buy, sell = (next(item for item in latest.parameter_snapshots if item.detail_id == key)
                     for key in ("electricity.buy", "electricity.sell"))
        self.assertEqual((buy.parameter_id, buy.value_used), (REGIONAL_ELECTRICITY_PARAMETER_ID, Decimal("0.5543")))
        self.assertEqual((sell.parameter_id, sell.value_used), (PROVINCIAL_ELECTRICITY_PARAMETER_ID, Decimal("0.6187")))
        for snapshot in (buy, sell):
            self.assertEqual(snapshot.source_version, "NCSC-2026-ELECTRICITY-2023")
            self.assertEqual(snapshot.factor_year, 2023)
            self.assertIn("因子来源发布日期 2025-12-31", snapshot.selection_reason)
            self.assertIn("库可用基准日 2026-03-01", snapshot.selection_reason)
            self.assertIn("本次选择日期 2026-03-01", snapshot.selection_reason)
        self.assertEqual(len(repository.list_all()), 2)
        self.assertIn(previous, repository.list_all())

    def test_chosen_annex_d_factor_cannot_fall_back_to_ordinary_average(self):
        with tempfile.TemporaryDirectory() as directory:
            catalog = SQLiteCatalogRepository(build_catalog_database(output_path=Path(directory) / "catalog.sqlite"))
            calculator = CarbonMaterialCalculator(parameter_resolver=create_g06_parameter_resolver(catalog))
            base = fuel_input()
            residual = NATIONAL_ELECTRICITY_EXCLUDING_MARKET_NONFOSSIL_PARAMETER_ID
            adopted = power_default(residual)
            retained = power_default(residual, as_of=OLD_DATE)
            ordinary = ElectricityConsumptionDetail(
                "power.residual", base.enterprise_id, STANDARD_ID, PERIOD, "100", "MWh",
                ElectricityAcquisitionMode.PURCHASED, ElectricityAttribute.ORDINARY,
                selected_factor_id=adopted.factor_id,
            )
            green = ElectricityConsumptionDetail(
                "power.green", base.enterprise_id, STANDARD_ID, PERIOD, "25", "MWh",
                ElectricityAcquisitionMode.PURCHASED, ElectricityAttribute.NONFOSSIL,
            )
            value = replace(base, electricity_details=(ordinary, green),
                            source_states=(*base.source_states,
                                           EmissionSourceState(SOURCE_PURCHASED_ELECTRICITY, EmissionSourceStatus.INVOLVED)))
            timestamp = datetime(2026, 3, 1, tzinfo=timezone.utc)
            outcome = calculator.calculate(value, calculated_at=timestamp)
            self.assertTrue(outcome.successful, outcome.problems)
            residual_snapshot = next(item for item in outcome.parameter_snapshots if item.detail_id == ordinary.detail_id)
            zero_snapshot = next(item for item in outcome.parameter_snapshots if item.detail_id == green.detail_id)
            self.assertEqual((residual_snapshot.parameter_id, residual_snapshot.value_used), (residual, Decimal("0.6096")))
            self.assertEqual(zero_snapshot.value_used, Decimal(0))
            stale = replace(value, electricity_details=(replace(ordinary, selected_factor_id=retained.factor_id), green))
            self.assertTrue(calculator.calculate(stale, calculated_at=timestamp).blocked)
