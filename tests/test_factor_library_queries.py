"""Offline factor browsing and applicability through the existing selectors."""

from collections import Counter
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from packages.application.catalog_queries import CatalogQueryService
from packages.application.factor_library import (
    CARBON, GENERAL, NEEDS_CONTEXT, NEEDS_EVIDENCE, NEEDS_MEASUREMENT, NO_MATCH, RESOLVED,
    AnnualFactorLibraryAssetError, FactorLibraryQuery, _annual_audit,
)
from packages.application.standard_profiles import standard_registry_for_profile
from packages.application.standard_registry import StandardRegistry
from packages.core.models import NationalFactorSnapshot
from packages.persistence import SQLiteCatalogRepository, build_catalog_database
from packages.reference_data import DEFAULT_SOURCE_PATH
from packages.standards.industry_electricity_scope import GEOGRAPHIC_POWER, MARKET_POWER
from packages.standards.national_default_factors import NationalFactorAssetError, resolve_national_default
from scripts.generate_annual_factor_library import ASSET, EXPECTED, generate


CERAMICS = "gbt_32151_52_2025"
GYPSUM = "gbt_32151_39_2025"


class FactorLibraryQueries(TestCase):
    @classmethod
    def setUpClass(cls):
        folder = TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        path = Path(folder.name) / "catalog.sqlite"
        build_catalog_database(DEFAULT_SOURCE_PATH, path)
        cls.repository = SQLiteCatalogRepository(path)

    def queries(self, *, as_of=date(2026, 11, 30), registry=None):
        return FactorLibraryQuery(CatalogQueryService(self.repository, as_of=as_of, standard_registry=registry))

    def test_offline_audit_matches_every_position_and_binding(self):
        self.assertEqual(ASSET.read_text(encoding="utf-8"), generate())
        query = self.queries()
        self.assertEqual(len(query.standards()), 53)
        actual = Counter(row.audit_status for standard in query.standards() if standard.standard_id not in (CARBON, GENERAL)
                         for row in query.standard_entries(standard.standard_id) if row.audit_status)
        self.assertEqual(actual, EXPECTED)

    def test_host_scope_limits_standard_entries_and_bindings(self):
        full = standard_registry_for_profile("full")
        gypsum = standard_registry_for_profile("building-gypsum")
        query = self.queries(registry=gypsum)
        self.assertEqual([row.standard_id for row in query.standards()], [GYPSUM])
        self.assertEqual(query.standard_entries(CARBON), ())
        self.assertEqual(len(query.national_entries()), len(self.queries(registry=full).national_entries()))
        entry = query.national_entries("ncsc-2026-elec-2023-national-residual")[0].entry
        self.assertTrue(query.national_history(entry))
        self.assertEqual({scope[0] for scope, _ in query.national_history(entry)}, {GYPSUM})
        custom = self.queries(registry=StandardRegistry((full.require(CARBON), full.require(GYPSUM))))
        self.assertEqual({row.standard_id for row in custom.standards()}, {CARBON, GYPSUM, GENERAL})

    def test_missing_or_corrupt_annual_index_keeps_official_entries_and_frozen_evidence(self):
        for contents in (None, "{", '{"schema_version": 1}', '{"schema_version": 1, "standards": {}}',
                         '{"schema_version": 1, "standards": {"gbt_32151_52_2025": {"invalid": []}}}'):
            with self.subTest(contents=contents), TemporaryDirectory() as folder:
                resource = Path(folder) / "annual_factor_library.json"
                if contents is not None:
                    resource.write_text(contents, encoding="utf-8")
                _annual_audit.cache_clear()
                self.addCleanup(_annual_audit.cache_clear)
                with patch("packages.application.factor_library.files", return_value=resource.parent):
                    query = self.queries()
                    self.assertEqual(len(query.standards()), 53)
                    self.assertTrue(query.standard_entries(GENERAL))
                    with self.assertRaisesRegex(AnnualFactorLibraryAssetError, "年度适用性资料"):
                        query.activities(CERAMICS)
                    with self.assertRaises(AnnualFactorLibraryAssetError):
                        query.standard_entries(CERAMICS, accounting_year=2026)
                    row = query.national_entries("ncsc-2026-elec-2023-national-average")[0]
                    scope, binding = query.national_history(row.entry)[0]
                    frozen = NationalFactorSnapshot(
                        binding.verification_id, binding.entry_revision, binding.binding_id,
                        binding.binding_revision, binding.asset_version, binding.asset_sha256,
                        binding.published_at, binding.source_url, str(binding.original_value), binding.original_unit,
                    )
                    current_entry, current_binding = query.catalog.find_national_reference_revision(frozen)
                    self.assertEqual(current_entry[0], row.entry)
                    self.assertEqual(current_binding, (scope, binding))

    def test_national_filters_keep_original_publication_and_source_category(self):
        query = self.queries()
        self.assertEqual(query.national_releases(), (2026, 2025))
        rows = query.national_entries(
            "全国平均 2025-12-31", release_year=2026, source_category="净购入电力与热力",
            published_on=date(2025, 12, 31), available_on=date(2026, 3, 1),
        )
        self.assertTrue(rows)
        factor = next(row for row in rows if row.entry.verification_id == "ncsc-2026-elec-2023-national-average")
        self.assertEqual((factor.entry.value_text, factor.entry.original_unit), ("0.5306", "kgCO₂/kWh"))
        self.assertTrue(factor.entry.publication_source_url)
        self.assertTrue(factor.entry.database_release_source_url)
        self.assertEqual(query.national_entries("数据库并无这个名字"), ())
        self.assertIn("农业生产", query.national_categories())

    def test_annual_differentiates_missing_conditions_and_audited_results(self):
        query = self.queries()
        self.assertEqual(query.standard_entries(CERAMICS, activity="power_in", accounting_year=2026)[0].status,
                         NEEDS_CONTEXT)
        result = query.standard_entries(CERAMICS, activity="power_in", accounting_year=2026,
                                        conditions={"factor_region": "全国"})[0]
        self.assertEqual((result.status, result.value), (RESOLVED, "0.5306"))
        self.assertEqual(result.national_entry_key, ("ncsc-2026-elec-2023-national-average", 1))
        wrong_region = query.standard_entries(CERAMICS, activity="power_in", accounting_year=2026,
                                              conditions={"factor_region": "宁夏"})[0]
        self.assertEqual(wrong_region.status, NO_MATCH)
        self.assertEqual(query.standard_entries(CERAMICS, activity="heat_in")[0].status, "国库缺同口径值")
        self.assertTrue(any(row.status == "国库有相关项，口径不同" for row in query.standard_entries(CERAMICS)))
        self.assertEqual(query.standard_entries(CERAMICS, query="找不到的活动"), ())
        self.assertEqual(query.standard_entries("gbt_32151_45_2024", activity="ore")[0].status, NEEDS_MEASUREMENT)

    def test_source_corruption_and_retirement_are_separate_from_no_match(self):
        query = self.queries()
        options = {"activity": "power_in", "accounting_year": 2026, "conditions": {"factor_region": "全国"}}
        with patch("packages.standards.industry_factor_policy.resolve_national_default",
                   side_effect=NationalFactorAssetError("bad")):
            self.assertEqual(query.standard_entries(CERAMICS, **options)[0].status, "因子资料异常")
        with patch("packages.standards.industry_factor_policy.resolve_national_default", return_value=None), patch(
            "packages.standards.industry_factor_policy.national_default_lifecycle_status", return_value="withdrawn"
        ):
            self.assertEqual(query.standard_entries(CERAMICS, **options)[0].status, "原适用值已变更")
        with patch.object(CatalogQueryService, "national_reference_entries", side_effect=NationalFactorAssetError("bad")):
            with self.assertRaises(NationalFactorAssetError):
                query.national_entries()

    def test_market_proof_uses_formal_policy_and_standard_zero_stays_distinct(self):
        query = self.queries()
        standard = "gbt_32151_51_2025"
        bare = {"power_accounting_scope": MARKET_POWER}
        self.assertEqual(query.standard_entries(standard, activity="power_in", accounting_year=2026,
                                               conditions=bare)[0].status, NEEDS_EVIDENCE)
        bad = bare | {"power_scope_evidence": "仅有一份材料"}
        self.assertEqual(query.standard_entries(standard, activity="power_in", accounting_year=2026,
                                               conditions=bad)[0].status, NEEDS_EVIDENCE)
        full = bare | {"power_scope_evidence": "合同｜结算凭证｜绿证"}
        item = query.standard_entries(standard, activity="power_in", accounting_year=2026, conditions=full)[0]
        self.assertEqual((item.status, item.value, item.national_entry_key), (RESOLVED, "0", None))
        context = {"power_accounting_scope": GEOGRAPHIC_POWER, "factor_region": "全国"}
        self.assertEqual(query.standard_entries(standard, activity="power_in", accounting_year=2026,
                                               conditions=context)[0].status, NEEDS_CONTEXT)

    def test_fluorinated_standard_gwp_and_work_condition_evidence(self):
        query = self.queries()
        standard = "gbt_32151_17_2023"
        rows = query.standard_entries(standard, activity="f_product", accounting_year=2026,
                                     conditions={"fluorinated_product": "SF6"})
        self.assertEqual(len(rows), 2)
        self.assertEqual((rows[1].status, rows[1].value, rows[1].national_entry_key), ("标准参数", "23900", None))
        self.assertEqual(rows[0].status, NEEDS_CONTEXT)
        conditions = {"fluorinated_product": "SF6", "sf6_high_purity_process": "否", "sf6_purity_pct": "99.9"}
        row = query.standard_entries(standard, activity="f_product", parameter="emission_pct",
                                     accounting_year=2026, conditions=conditions)[0]
        self.assertEqual(row.status, NEEDS_EVIDENCE)

    def test_carbon_uses_real_period_and_explicit_direction(self):
        query = self.queries()
        conditions = {"direction": "purchased", "geographic_level": "全国",
                      "electricity_attribute": "ORDINARY", "table_number": "1"}
        start, end = date(2023, 11, 12), date(2024, 1, 10)
        with patch("packages.standards.carbon_material_national_defaults.resolve_national_default",
                   wraps=resolve_national_default) as resolve:
            query.standard_entries(CARBON, activity="electricity", conditions=conditions,
                                   period_start=start, period_end=end)
        self.assertTrue(resolve.call_args_list)
        for call in resolve.call_args_list:
            self.assertEqual((call.args[3].start, call.args[3].end, call.kwargs["direction"]),
                             (start, end, "purchase"))
        rows = query.standard_entries(CARBON, activity="electricity", accounting_year=2023,
                                     conditions=conditions | {"factor_mode": "MANUAL"})
        self.assertFalse(any(row.national_entry_key for row in rows))
