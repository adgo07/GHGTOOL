"""Same-period activity review freezes only evidence available at calculation."""
from dataclasses import replace
from datetime import timedelta
import json
import unittest

from packages.application.carbon_accounting import CarbonAccountingUseCase
from packages.core.models import ParameterSelectionMethod, ParameterSnapshot, RecordStatus
from packages.persistence.in_memory_records import InMemoryRecordRepository
from tests.test_carbon_accounting_usecase import NOW, _QueueCalculator, _outcome


def snapshot(amount, row, *, zone="宁夏", value="0.6187", boundary="全厂", offset=0):
    outcome = _outcome(row)
    raw = {
        "boundary_confirmed": True, "boundary_component_ids": ["factory"], "source_states": [],
        "reporting_data": {"boundary_description": boundary},
        "electricity_details": [{"detail_id": row, "acquisition_mode": "PURCHASED",
            "attribute": "ORDINARY", "electricity_unit": "MWh", "electricity_amount": amount}],
    }
    evidence = replace(outcome.evidence, raw_input_snapshot_json=json.dumps(raw))
    factor = ParameterSnapshot("snapshot.power", "power", "power.factor", value, "tCO2/MWh",
        "publication", "2023", next(iter(ParameterSelectionMethod)), "计量依据",
        outcome.input.standard_id, NOW, detail_id=row, source_location=zone, factor_year=2023)
    return replace(outcome, evidence=evidence, parameter_snapshots=(factor,),
                   result=replace(outcome.result, calculated_at=NOW + timedelta(seconds=offset)))


class CarbonRecordComparisonTests(unittest.TestCase):
    def test_cross_adapter_tenfold_input_and_factor_change_survive_baseline_deletion(self):
        baseline = snapshot("86400", "gui.power", zone="全国", value="0.5306")
        changed = snapshot("864000", "excel.power", offset=1)
        repo = InMemoryRecordRepository()
        service = CarbonAccountingUseCase(_QueueCalculator(baseline, changed), repo)
        old = service.calculate(None).record
        new = service.calculate(None).record
        self.assertEqual(old.status, RecordStatus.COMPLETED)
        self.assertEqual(new.status, RecordStatus.COMPLETED_WITH_WARNINGS)
        self.assertIn("900.00%", new.problems[0].message)
        self.assertIn("86400 → 864000 MWh", new.problems[0].message)
        self.assertEqual(new.problems, new.calculation_result.problems)
        repo.delete(old.record_id, actor="tester", reason="已核对")
        comparison = repo.get_trace_snapshot(new.record_id)["same_period_comparison"]
        self.assertEqual(comparison["previous_record_id"], old.record_id)
        self.assertIn("0.5306 tCO₂/MWh（全国，2023）", comparison["factor_changes"][0])
        self.assertIn("0.6187 tCO₂/MWh（宁夏，2023）", comparison["factor_changes"][0])

    def test_threshold_zero_and_different_boundaries(self):
        for previous, current, boundary, comparable in [
            ("100", "300", "全厂", True), ("0", "100", "全厂", True),
            ("100", "1000", "车间", False),
        ]:
            with self.subTest(previous=previous, current=current, boundary=boundary):
                repo = InMemoryRecordRepository()
                service = CarbonAccountingUseCase(_QueueCalculator(
                    snapshot(previous, "power"), snapshot(current, "power", boundary=boundary, offset=1)), repo)
                service.calculate(None)
                record = service.calculate(None).record
                self.assertFalse(record.problems)
                self.assertEqual("same_period_comparison" in repo.get_trace_snapshot(record.record_id), comparable)

    def test_total_difference_shows_signed_percentage_except_for_zero_baseline(self):
        for old, new, expected in (
            ("80", "100", "20.00 tCO₂（+25.00%）"),
            ("80", "60", "-20.00 tCO₂（-25.00%）"),
            ("80", "80", "0.00 tCO₂（0.00%）"),
            ("-80", "-60", "20.00 tCO₂（+25.00%，以上次总量绝对值为基准）"),
            ("0", "60", "60.00 tCO₂。"),
        ):
            with self.subTest(old=old, new=new):
                before, after = snapshot("100", "power"), snapshot("100", "power", offset=1)
                repo = InMemoryRecordRepository()
                service = CarbonAccountingUseCase(_QueueCalculator(
                    replace(before, result=replace(before.result, total_amount=old)),
                    replace(after, result=replace(after.result, total_amount=new))), repo)
                service.calculate(None)
                record = service.calculate(None).record
                summary = repo.get_trace_snapshot(record.record_id)["same_period_comparison"]["summary"]
                self.assertIn(expected, summary)
                if old == "0":
                    self.assertNotIn("%", summary)

    def test_steam_and_fuel_review_and_ambiguous_electricity_rows(self):
        def quantities(marker, number, offset):
            item = snapshot(number, marker, offset=offset)
            raw = json.loads(item.evidence.raw_input_snapshot_json)
            # Neither of these two purchase lines has a unique cross-adapter match.
            raw["electricity_details"].append(dict(raw["electricity_details"][0], detail_id=f"{marker}.second"))
            raw["purchased_heat"] = [{"line_id": marker, "steam_kind": "SATURATED",
                "amount": {"value": number, "unit": "t"}}]
            raw["fuel_inputs"] = [{"fuel_id": marker, "fuel_type": "NATURAL_GAS",
                "activity": {"value": number, "unit": "ten_thousand_Nm3"}}]
            return replace(item, evidence=replace(item.evidence, raw_input_snapshot_json=json.dumps(raw)))

        service = CarbonAccountingUseCase(_QueueCalculator(
            quantities("workbook", "5", 0), quantities("desktop", "50", 1)), InMemoryRecordRepository())
        service.calculate(None)
        issues = service.calculate(None).problems
        self.assertEqual(len(issues), 2)
        self.assertIn("5 → 50 t", issues[0].message)
        self.assertIn("5 → 50 万 Nm³", issues[1].message)

    def test_other_enterprise_or_period_does_not_create_a_baseline(self):
        from datetime import date
        from packages.core.models import AccountingPeriod, PeriodType

        different_period = AccountingPeriod(PeriodType.ANNUAL, date(2024, 1, 1), date(2024, 12, 31))
        for changes in ({"enterprise_name": "另一家企业"}, {"period": different_period}):
            with self.subTest(changes=changes):
                baseline = snapshot("100", "power")
                snapshot_input = replace(baseline.evidence.input_snapshot, **changes)
                baseline = replace(baseline, evidence=replace(baseline.evidence, input_snapshot=snapshot_input))
                repo = InMemoryRecordRepository()
                service = CarbonAccountingUseCase(_QueueCalculator(baseline, snapshot("1000", "power", offset=1)), repo)
                service.calculate(None)
                current = service.calculate(None).record
                self.assertEqual(current.status, RecordStatus.COMPLETED)
                self.assertNotIn("same_period_comparison", repo.get_trace_snapshot(current.record_id))

    def test_history_unavailable_does_not_block_formal_calculation(self):
        class UnreadableHistory(InMemoryRecordRepository):
            def list_all(self):
                raise RuntimeError("unavailable")
        outcome = CarbonAccountingUseCase(_QueueCalculator(snapshot("100", "power")), UnreadableHistory()).calculate(None)
        self.assertIsNotNone(outcome.record)
        self.assertEqual(outcome.problems[0].code, "CAR-REVIEW-HISTORY-UNAVAILABLE")
