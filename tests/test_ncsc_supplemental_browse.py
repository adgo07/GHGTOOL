"""Regression checks for the supplemental official reference batches."""

from datetime import date
import json
import re
from unittest import TestCase

from packages.standards.national_default_factors import _parse_asset, national_factor_reference_view


class NationalSupplementalBrowseTests(TestCase):
    def test_edition_and_scenario_specific_sources_are_retained_for_browsing(self):
        expected = {
            "NCSC-2026-BIOMASS": 30,
            "NCSC-2026-PRODUCT-INTENSITY": 2,
            "NCSC-2026-CCER-GRID-BASELINE": 70,
            "NCSC-2025-GWP-AR5": 17,
            "NCSC-2026-GWP-AR5": 17,
            "NCSC-2025-HISTORICAL-PROCESS": 40,
            "NCSC-2025-HISTORICAL-FUEL-FUGITIVE": 53,
            "NCSC-2025-HISTORICAL-AGRICULTURE": 98,
            "NCSC-2025-HISTORICAL-WASTE": 29,
        }
        grouped = {version: [] for version in expected}
        for entry, bound in national_factor_reference_view():
            if entry.source_version not in expected:
                continue
            if entry.source_version not in {"NCSC-2025-HISTORICAL-PROCESS", "NCSC-2025-HISTORICAL-AGRICULTURE"}:
                self.assertTrue(entry.reference_only)
                self.assertFalse(bound)
            grouped[entry.source_version].append(entry)
        self.assertEqual({version: len(entries) for version, entries in grouped.items()}, expected)

        gwp = [entry for version, entries in grouped.items() if version.endswith("GWP-AR5")
               for entry in entries if "／CH₄。" in entry.source_location]
        self.assertEqual({(entry.edition_year, entry.available_from, entry.value_text) for entry in gwp}, {
            (2025, date(2025, 1, 10), "28"), (2026, date(2026, 3, 1), "28"),
        })
        self.assertNotEqual(gwp[0].verification_id, gwp[1].verification_id)
        self.assertTrue(all(entry.factor_year is None for entry in gwp))

        ccer = grouped["NCSC-2026-CCER-GRID-BASELINE"]
        missing = [entry for entry in ccer if entry.value_text == "--"]
        self.assertEqual({entry.factor_year for entry in missing}, {2020, 2021})
        self.assertEqual(len(missing), 4)
        self.assertTrue(all("西南区域电网" in entry.source_location for entry in missing))
        self.assertEqual(sum(entry.published_at == date(2026, 6, 15) for entry in ccer), 66)
        self.assertEqual(sum(entry.value_text == "--" for entry in grouped["NCSC-2025-HISTORICAL-AGRICULTURE"]), 6)

        waste = grouped["NCSC-2025-HISTORICAL-WASTE"]
        self.assertEqual(sum(entry.value_text == "--" for entry in waste), 1)
        disputed_years = {
            int(match[1]) for entry in waste if "引用年份待发布方核实" in entry.source_location
            if (match := re.search(r"《(\d{4})年IPCC清单指南》", entry.source_location))
        }
        self.assertEqual(disputed_years, set(range(2007, 2015)))

        historical, = [entry for entry in grouped["NCSC-2025-HISTORICAL-FUEL-FUGITIVE"]
                       if "／电煤。" in entry.source_location]
        self.assertEqual((historical.value_text, historical.original_unit), ("96.9", "tCO₂/TJ"))
        current, = [entry for entry, _ in national_factor_reference_view()
                    if entry.verification_id.lower() == "ncsc-2026-other-coal-power-co2"]
        self.assertEqual((current.value_text, current.original_unit), ("96.2", "tCO₂/TJ"))
        self.assertNotEqual(current.source_version, historical.source_version)

    def test_reference_only_purpose_blocks_a_hypothetical_binding(self):
        entries = [entry for entry, _ in national_factor_reference_view()
                   if entry.source_version in {"NCSC-2026-PRODUCT-INTENSITY", "NCSC-2026-CCER-GRID-BASELINE"}
                   and entry.value_text in {"1.60", "0.9531"}]
        self.assertGreaterEqual(len(entries), 2)
        for entry in entries:
            with self.subTest(entry=entry.verification_id):
                asset = {
                    "asset_version": "test.reference.only",
                    "entries": [{
                        "verification_id": entry.verification_id, "factor_id": entry.factor_id,
                        "value": entry.value_text, "unit": entry.original_unit, "source_id": entry.source_id,
                        "source_version": entry.source_version, "source_url": entry.source_url,
                        "source_location": entry.source_location, "factor_year": entry.factor_year,
                        "applicability": entry.applicability, "reference_only": entry.reference_only,
                    }],
                    "bindings": [{"verification_id": entry.verification_id}],
                }
                with self.assertRaisesRegex(ValueError, "只供指定场景查阅"):
                    _parse_asset(json.dumps(asset))
