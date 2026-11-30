"""Compare registered values with the original table transcriptions."""

import csv
from datetime import date
import json
from pathlib import Path
from unittest import TestCase

from packages.standards.national_default_factors import _parse_asset, national_factor_reference_view


GOVERNANCE = Path(__file__).resolve().parents[1] / "docs/governance"


class NationalReferenceTranscriptTests(TestCase):
    def test_reference_rows_preserve_original_units_and_exact_decimal_text(self):
        entries = {entry.verification_id: entry for entry, _ in national_factor_reference_view()}
        cases = (
            ("NCSC_2026_COMBUSTION_FUGITIVE_WASTE_EVIDENCE.md", 114, 107),
            ("NCSC_2026_AGRICULTURE_EVIDENCE.md", 28, 28),
            ("NCSC_2026_LIVESTOCK_PARAMETERS_EVIDENCE.md", 135, 135),
        )
        for name, expected_rows, expected_entries in cases:
            identifiers = set()
            checked = 0
            for line in (GOVERNANCE / name).read_text(encoding="utf-8").splitlines():
                if "| `ncsc-2026-" not in line:
                    continue
                group, subject, amount, unit, variation, identifier = (cell.strip() for cell in line.strip("|").split("|"))
                key = identifier.strip("`")
                if not key.startswith("ncsc-2026-"):
                    continue
                with self.subTest(group=group, subject=subject, unit=unit):
                    entry = entries[key]
                    self.assertEqual((entry.value_text, entry.original_unit), (amount, unit))
                    self.assertIn(f"／{subject}", entry.source_location)
                    self.assertIn(f"变异系数（%）为 {variation}", entry.applicability)
                    self.assertEqual(entry.available_from, date(2026, 3, 1))
                    self.assertIsNone(entry.factor_year)
                identifiers.add(key)
                checked += 1
            self.assertEqual(checked, expected_rows)
            self.assertEqual(len(identifiers), expected_entries)
        reused = entries["ncsc-2026-combustion-natural-gas-lower-heating-value"]
        self.assertEqual(reused.source_location.count("／低位发热量"), 8)

    def test_missing_manure_values_are_readable_and_cannot_become_zero(self):
        missing = [(entry, bound) for entry, bound in national_factor_reference_view() if entry.value_text == "/"]
        self.assertEqual(len(missing), 6)
        for entry, bound in missing:
            self.assertFalse(bound)
            self.assertIn("原表该格为缺值标记", entry.applicability)
            self.assertIn("水牛", entry.source_location)
        entry = missing[0][0]
        asset = {
            "asset_version": "test-missing",
            "entries": [{
                "verification_id": entry.verification_id, "factor_id": entry.factor_id,
                "value": "/", "unit": entry.original_unit, "source_id": entry.source_id,
                "source_version": entry.source_version, "source_url": entry.source_url,
                "source_location": entry.source_location, "factor_year": None,
                "applicability": entry.applicability,
            }],
            "bindings": [{"verification_id": entry.verification_id, "value": "0"}],
        }
        with self.assertRaisesRegex(ValueError, "原表缺值只供查阅"):
            _parse_asset(json.dumps(asset))

    def test_power_compliance_original_values_are_available_for_reference_only(self):
        entries = {entry.verification_id: (entry, bound) for entry, bound in national_factor_reference_view()
                   if entry.verification_id.startswith("ncsc-2026-ets-")}
        source = Path(__file__).resolve().parents[1] / "packages/standards/national_default_factors.json"
        asset = json.loads(source.read_text(encoding="utf-8"))
        self.assertEqual(len(entries), 52)
        self.assertTrue(all(entry.reference_only and not bound for entry, bound in entries.values()))
        discrepancy, = [entry for entry, _ in entries.values() if entry.original_unit == "%%"]
        self.assertEqual(discrepancy.value_text, "98")
        self.assertIn("原表单位为 %，详情单位为 %%", discrepancy.source_location)
        guidance, = [entry for entry, _ in entries.values() if entry.value_text == "--"]
        self.assertIn("其他非常规燃煤锅炉按循环流化床缺省值取值", guidance.source_location)
        first, = [row for row in asset["entries"] if row["verification_id"] == discrepancy.verification_id]
        hypothetical = {"asset_version": "test-ets", "entries": [first],
                        "bindings": [{"verification_id": discrepancy.verification_id}]}
        with self.assertRaisesRegex(ValueError, "只供指定场景查阅"):
            _parse_asset(json.dumps(hypothetical))

    def test_historical_and_credit_market_reference_rows_keep_distinct_scope(self):
        references = national_factor_reference_view()
        market = [(entry, bound) for entry, bound in references
                  if entry.verification_id.startswith("ncsc-2026-ccer-grid-baseline-")]
        self.assertEqual(len(market), 70)
        self.assertTrue(all(entry.reference_only and not bound for entry, bound in market))
        self.assertEqual(sum(entry.value_text == "--" for entry, _ in market), 4)
        self.assertEqual(sum(entry.published_at == date(2026, 6, 15) for entry, _ in market), 66)
        for source, count in (("NCSC-2025-HISTORICAL-FUEL-FUGITIVE", 53),
                              ("NCSC-2025-HISTORICAL-WASTE", 29), ("NCSC-2025-GWP-AR5", 17)):
            older = [(entry, bound) for entry, bound in references if entry.source_version == source]
            self.assertEqual(len(older), count)
            self.assertTrue(all(entry.reference_only and not bound and entry.available_from == date(2025, 1, 10)
                                for entry, bound in older))
        agriculture = [(entry, bound) for entry, bound in references
                       if entry.verification_id.startswith("ncsc-2025-historical-agriculture-")]
        self.assertEqual(len(agriculture), 98)
        self.assertEqual(sum(entry.value_text == "--" and not bound for entry, bound in agriculture), 6)
        self.assertEqual(sum(bound for _, bound in agriculture), 92)
        qualified = [entry for entry, bound in references
                     if entry.verification_id.startswith("ncsc-2025-historical-process-") and bound]
        self.assertEqual(len(qualified), 22)
        self.assertTrue(all(entry.available_from == date(2025, 1, 10) and not entry.published_at for entry in qualified))

    def test_industry_view_conflicts_are_scoped_and_cv_only_diff_stays_distinct(self):
        references = national_factor_reference_view()
        other_views = [entry for entry, _ in references if entry.source_version == "NCSC-2026-INDUSTRY-DETAIL"]
        self.assertEqual(len(other_views), 19)
        self.assertTrue(all(entry.reference_only for entry in other_views))
        master = [entry for entry, _ in references if entry.edition_year == 2026 and entry.excluded_binding_standard_ids]
        self.assertEqual(sum(len(entry.excluded_binding_standard_ids) for entry in master), 18)
        nitrate, = [entry for entry, _ in references
                    if entry.verification_id == "ncsc-2026-process-nitric-acid-dual-pressure"]
        self.assertEqual(nitrate.excluded_binding_standard_ids, ())
        self.assertIn("按源视图显示 19.6%", nitrate.applicability)
        alternate, = [entry for entry in other_views if "双加压法" in entry.source_location]
        self.assertEqual((alternate.value_text, alternate.original_unit), (nitrate.value_text, nitrate.original_unit))
        self.assertIn("行业表变异系数（%）为 --", alternate.applicability)

        path = Path(__file__).resolve().parents[1] / "packages/standards/national_default_factors.json"
        source = json.loads(path.read_text(encoding="utf-8"))
        ids = {entry.verification_id for entry in master}
        for row in source["entries"]:
            if row["verification_id"] not in ids:
                continue
            binding = {
                "verification_id": row["verification_id"], "standard_id": row["excluded_binding_standard_ids"][0],
                "role": "test.factor", "subject_id": "测试物料", "region": None, "direction": None,
                "valid_from": None, "valid_to": None, "unit": row["unit"], "value": row["value"],
                "applicability_evidence": "验证特定行业不能自动采用。",
            }
            asset = {"asset_version": "test-conflict", "entries": [row], "bindings": [binding]}
            with self.assertRaisesRegex(ValueError, "行业视图存在口径冲突"):
                _parse_asset(json.dumps(asset))
            binding["standard_id"] = "test.other-authorized-standard"
            _parse_asset(json.dumps(asset))

    def test_first_edition_generic_use_disputes_cannot_reenter_the_resolver(self):
        expected = {
            "ncsc-2025-historical-process-904d969d48bca974": "0.522",
            "ncsc-2025-historical-process-b0f9efe58380a882": "0.595",
            "ncsc-2025-historical-process-f745c7d91ff52efd": "0.318",
            "ncsc-2025-historical-process-df99c3ae0b46f769": "0.298",
        }
        entries = {entry.verification_id: (entry, bound) for entry, bound in national_factor_reference_view()}
        path = Path(__file__).resolve().parents[1] / "packages/standards/national_default_factors.json"
        source = json.loads(path.read_text(encoding="utf-8"))
        raw = {entry["verification_id"]: entry for entry in source["entries"]}
        for identifier, value in expected.items():
            with self.subTest(identifier=identifier):
                entry, bound = entries[identifier]
                self.assertEqual(entry.value_text, value)
                self.assertTrue(entry.reference_only)
                self.assertFalse(bound)
                attempted = {"asset_version": "test-conflict-2025", "entries": [raw[identifier]],
                             "bindings": [{"verification_id": identifier}]}
                with self.assertRaisesRegex(ValueError, "只供指定场景查阅"):
                    _parse_asset(json.dumps(attempted))

    def test_first_edition_industry_transcripts_keep_separate_source_scopes(self):
        entries = national_factor_reference_view()
        cases = (
            ("industry-alias-conflicts-2025.csv", "NCSC-2025-INDUSTRY-CONFLICT", 6, "行业表值", "行业表单位", False),
            ("industry-carbonates-confirmed-2025.csv", "NCSC-2025-INDUSTRY-CARBONATE", 8, "行业值", "单位", True),
        )
        for filename, scope, count, value_key, unit_key, allowed in cases:
            with (GOVERNANCE / "ncsc-source" / filename).open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            scoped = [(entry, bound) for entry, bound in entries if entry.source_version == scope]
            self.assertEqual(len(scoped), count)
            for entry, bound in scoped:
                with self.subTest(entry=entry.verification_id):
                    row, = [row for row in rows if f'／{row["行业原表路径"]}／{row["对象"]}。' in entry.source_location]
                    self.assertEqual((entry.value_text, entry.original_unit), (row[value_key], row[unit_key]))
                    self.assertEqual(bound, allowed)
                    self.assertEqual(entry.reference_only, not allowed)
                    self.assertEqual(entry.available_from, date(2025, 1, 10))
                    self.assertIsNone(entry.published_at)
                    detail = row.get("行业详情数值")
                    if detail:
                        self.assertIn(f"行业详情值 {detail}。", entry.source_location)
                        self.assertIn(row["行业详情来源说明"], entry.source_location)
