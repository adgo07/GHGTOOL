"""Exercise immutable production package changes and selection on their effective dates."""

from copy import deepcopy
from datetime import date
from decimal import Decimal
import json
from unittest import TestCase
from unittest.mock import patch

from packages.application.carbon_accounting import create_g06_parameter_resolver
from packages.core.models import AccountingPeriod, PeriodType
from packages.core.parameter_resolution import ParameterResolutionContext
from packages.standards.carbon_material_national_defaults import STANDARD_ID
from packages.standards.catalog import EmptyCatalogRepository
from packages.standards.national_default_factors import (
    NationalFactorAssetError, NationalFactorBindingOverlapError, _parse_asset, asset_digest,
    national_default_lifecycle_status,
    national_factor_binding_history, national_factor_reference_view, resolve_national_default,
)
from scripts.validate_national_factor_release import validate_release


EARLY = date(2026, 2, 28)
EFFECTIVE = date(2026, 3, 1)
FULL_YEAR = AccountingPeriod(PeriodType.CUSTOM, date(2025, 1, 1), date(2025, 12, 31))
FIRST_HALF = AccountingPeriod(PeriodType.CUSTOM, date(2025, 1, 1), date(2025, 6, 30))
EVIDENCE = "https://www.mee.gov.cn/official-release"


def entry(name, value, year, **extra):
    return {
        "verification_id": f"verified.{name}", "factor_id": f"factor.{name}", "value": value, "unit": "tCO2/GJ",
        "source_id": "NCSC-FACTOR-DB", "source_version": f"NCSC-{year}",
        "source_url": "https://data.ncsc.org.cn/factories/factor", "source_location": "测试位置",
        "factor_year": 2025, "edition_year": year, "available_from": f"{year}-01-01",
        "database_release_source_url": EVIDENCE, "checked_at": f"{year}-01-01",
        "applicability": "测试适用说明", **extra,
    }


def binding(name, value, **extra):
    return {
        "binding_id": f"binding.{name}", "verification_id": f"verified.{name}", "value": value, "unit": "tCO2/GJ",
        "standard_id": "standard.test", "role": "heat.factor", "subject_id": "heat", "region": None,
        "direction": None, "valid_from": None, "valid_to": None, "selection_policy": "latest_available_edition",
        "applicability_evidence": "测试绑定依据", **extra,
    }


def event(action, **extra):
    return {"binding_id": "binding.current", "action": action, "effective_from": EFFECTIVE.isoformat(),
            "evidence_url": EVIDENCE, "reason": "测试声明", **extra}


def evolve(previous):
    return {**deepcopy(previous), "asset_version": "ncsc-verified-v2", "previous_asset_sha256": asset_digest(previous)}


def lookup(as_of, period=FULL_YEAR, **selection):
    return resolve_national_default("standard.test", "heat.factor", "heat", period, as_of=as_of, **selection)


def status(as_of, period=FULL_YEAR, **selection):
    return national_default_lifecycle_status("standard.test", "heat.factor", "heat", period, as_of=as_of, **selection)


class NationalFactorLifecycleTests(TestCase):
    def setUp(self):
        self.previous = {
            "asset_version": "ncsc-verified-v1",
            "entries": [entry("old", "0.24", 2025), entry("current", "0.25", 2026)],
            "bindings": [binding("old", "0.24"), binding("current", "0.25")],
        }

    def use_asset(self, package):
        loaded = _parse_asset(json.dumps(package), production=True)
        replacement = patch("packages.standards.national_default_factors._national_asset", return_value=loaded)
        self.addCleanup(replacement.stop)
        replacement.start()
        return loaded

    def validate(self, package):
        return validate_release(json.dumps(package), json.dumps(self.previous))

    def test_newly_loaded_edition_keeps_old_as_of_until_new_availability(self):
        package = evolve(self.previous)
        package["entries"].append(entry("next", "0.26", 2027))
        package["bindings"].append(binding("next", "0.26"))
        self.validate(package)
        self.use_asset(package)
        old = lookup(date(2025, 12, 31))
        self.assertEqual((old.value, old.binding_id, old.entry_revision, old.asset_sha256),
                         (Decimal("0.24"), "binding.old", 1, asset_digest(package)))
        self.assertEqual(lookup(EFFECTIVE).value, Decimal("0.25"))
        self.assertEqual(lookup(date(2027, 1, 1)).value, Decimal("0.26"))

    def test_withdrawal_blocks_latest_and_all_older_candidates_for_same_scope(self):
        package = evolve(self.previous)
        package["lifecycle"] = [event("withdrawn")]
        # This other direction is kept explicitly and does not inherit the withdrawal.
        package["bindings"].append(binding("other", "0.24", verification_id="verified.old", direction="export"))
        self.validate(package)
        self.use_asset(package)
        self.assertEqual(lookup(EARLY).binding_id, "binding.current")
        self.assertIsNone(lookup(EFFECTIVE))
        self.assertEqual(status(EFFECTIVE), "withdrawn")
        self.assertIsNone(lookup(EFFECTIVE, factor_id="factor.old"))
        self.assertEqual(status(EFFECTIVE, factor_id="factor.old"), "withdrawn")
        self.assertEqual(lookup(EFFECTIVE, direction="export").binding_id, "binding.other")
        ((_, retired),) = national_factor_binding_history("verified.current", as_of=EFFECTIVE)
        self.assertEqual((retired.lifecycle_status, retired.lifecycle_effective_from), ("withdrawn", EFFECTIVE))
        states = {row.verification_id: (row.lifecycle_status, bound)
                  for row, bound in national_factor_reference_view(as_of=EFFECTIVE)}
        self.assertEqual(states["verified.current"], ("withdrawn", False))
        self.assertEqual(states["verified.old"], ("active", True))

    def test_explicit_corrected_revision_changes_only_at_effective_date(self):
        package = evolve(self.previous)
        package["entries"].append(entry(
            "corrected", "0.27", 2026, entry_revision=2, revises_verification_id="verified.current",
        ))
        package["bindings"].append(binding("corrected", "0.27", binding_revision=2))
        package["lifecycle"] = [event("superseded", replacement_binding_id="binding.corrected")]
        self.validate(package)
        self.use_asset(package)
        self.assertEqual(lookup(EARLY).value, Decimal("0.25"))
        corrected = lookup(EFFECTIVE)
        self.assertEqual((corrected.value, corrected.entry_revision, corrected.binding_revision),
                         (Decimal("0.27"), 2, 2))
        self.assertIsNone(lookup(EFFECTIVE, factor_id="factor.current"))
        self.assertEqual(status(EFFECTIVE, factor_id="factor.current"), "superseded")

    def test_scope_narrowing_allows_matching_period_and_blocks_removed_period(self):
        package = evolve(self.previous)
        package["bindings"].append(binding(
            "scoped", "0.25", verification_id="verified.current", binding_revision=2,
            valid_from="2025-01-01", valid_to="2025-06-30",
        ))
        package["lifecycle"] = [event("scope_narrowed", replacement_binding_id="binding.scoped")]
        self.validate(package)
        self.use_asset(package)
        self.assertEqual(lookup(EARLY).binding_id, "binding.current")
        self.assertEqual(lookup(EFFECTIVE, FIRST_HALF).binding_id, "binding.scoped")
        self.assertIsNone(lookup(EFFECTIVE))
        self.assertEqual(status(EFFECTIVE), "scope_narrowed")
        self.assertIsNone(status(EFFECTIVE, FIRST_HALF))

    def test_version_gate_rejects_silent_edits_and_untraceable_previous_package(self):
        modified = deepcopy(self.previous)
        modified["entries"][1]["value"] = "0.26"
        modified["bindings"][1]["value"] = "0.26"
        with self.assertRaisesRegex(ValueError, "连续的新生产版次"):
            self.validate(modified)
        modified = evolve(modified)
        with self.assertRaisesRegex(ValueError, "上一批准包摘要"):
            self.validate(modified)
        modified["previous_asset_sha256"] = asset_digest(self.previous)
        with self.assertRaisesRegex(ValueError, "原地改写已发布条目"):
            self.validate(modified)
        modified = evolve(self.previous)
        modified["bindings"][1]["applicability_evidence"] = "改写的内容"
        with self.assertRaisesRegex(ValueError, "原地改写已发布绑定"):
            self.validate(modified)

    def test_overlap_is_an_asset_error_and_hosts_are_checked_by_source_type(self):
        package = deepcopy(self.previous)
        package["entries"].append(entry("overlap", "0.40", 2026))
        package["bindings"].append(binding("overlap", "0.40"))
        with self.assertRaisesRegex(NationalFactorAssetError, r"重叠.*binding.current.*binding.overlap"):
            self.use_asset(package)
        for field, bad_host in (("source_url", "www.mee.gov.cn"), ("source_url", "data.ncsc.org.cn.example.com"),
                                ("database_release_source_url", "data.ncsc.org.cn"),
                                ("publication_source_url", "example.com")):
            package = deepcopy(self.previous)
            package["entries"][0][field] = f"https://{bad_host}/factor"
            with self.subTest(field=field, host=bad_host), self.assertRaisesRegex(ValueError, "官方来源链接"):
                self.use_asset(package)
        package = deepcopy(self.previous)
        package["asset_version"] = "trust-me"
        package["entries"][0]["source_id"] = "source.unverified"
        with self.assertRaisesRegex(ValueError, "生产包版次"):
            self.use_asset(package)
        self.use_asset(self.previous)
        self.assertIsNone(lookup(EFFECTIVE, region="unmatched"))

    def test_carbon_resolver_reports_conflict_separately_from_absent_default(self):
        resolver = create_g06_parameter_resolver(EmptyCatalogRepository())
        context = ParameterResolutionContext("car-par-k1", STANDARD_ID, FULL_YEAR, as_of=EFFECTIVE)
        with patch("packages.standards.national_default_factors._bindings",
                   side_effect=NationalFactorBindingOverlapError("重叠／测试绑定")):
            result = resolver.resolve(context)
        self.assertTrue(result.blocked)
        self.assertIsNone(result.recommended)
        self.assertEqual(result.warnings[0].code, "CAR-VAL-NATIONAL-ASSET")
        self.assertIn("重叠", result.warnings[0].message)
        self.assertNotIn("测试绑定", result.warnings[0].message)
        with patch("packages.standards.national_default_factors._bindings", return_value={}):
            absent = resolver.resolve(context)
        self.assertEqual(absent.warnings[0].code, "CAR-VAL-NATIONAL-DEFAULT-UNAVAILABLE")
