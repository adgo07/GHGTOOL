"""B-HEAT正式领域链：真实目录、边界和不可变记录保护。"""
from contextlib import contextmanager
from dataclasses import replace
from decimal import Decimal
from datetime import date
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from packages.application.carbon_accounting import CarbonAccountingUseCase, create_g06_parameter_resolver
from packages.application.carbon_material_input_codec import encode_canonical_input, decode_canonical_input
from packages.core.models import ParameterType
from packages.core.parameter_resolution import ParameterResolutionContext
from packages.persistence import InMemoryRecordRepository, SQLiteCatalogRepository, build_catalog_database
from packages.reference_data import DEFAULT_SOURCE_PATH
from packages.standards.carbon_material import (
    STANDARD_ID, CarbonMaterialCalculator, HeatInput, HeatFactorMode, InputValue, ParameterSourceKind,
    SOURCE_PURCHASED_HEAT, EmissionSourceState, EmissionSourceStatus,
)
from packages.standards.carbon_material_business_policy import evaluate_heat_factor, heat_binding_conditions
from scripts.project_heat_rules import verify_heat_projection
from tests.carbon_national_fixture import retired_catalog_resolver
from tests.test_b1_fuel_lifecycle import fuel_input, parameter


def historical_heat_context(resolver, resolution, *, business_source):
    """仅核验同次实际选择的目录绑定，不另行解析或以数值猜测身份。"""
    current = {"origin": "CATALOG", "binding_status": "ABSENT", "business_source": business_source}
    if resolver is None or resolution is None:
        return current
    association = resolver.reference_binding_for(resolution)
    binding = association.binding
    conditions = heat_binding_conditions()
    if binding is not None and any(tags["binding_id"] == binding.binding_id
                                   and tags["parameter_id"] == binding.parameter_id for tags in conditions):
        return {**current, "binding_status": "VERIFIED", "binding_id": binding.binding_id,
                "parameter_id": binding.parameter_id}
    return current


@contextmanager
def forbid_old_steam_tables():
    with (
        patch("packages.standards.carbon_material.saturated_steam_enthalpy",
              side_effect=AssertionError("不得回退到 C.4")),
        patch("packages.standards.carbon_material.superheated_steam_enthalpy",
              side_effect=AssertionError("不得回退到 C.5")),
    ):
        yield


def heat(**changes):
    defaults = dict(line_id="heat.test", amount="1000", enthalpy="2800",
                    manual_enthalpy=True, source_boundary="OUTSIDE_ENTERPRISE")
    defaults.update(changes)
    return HeatInput(**defaults)


def input_with(line):
    value = fuel_input()
    value = replace(value, period=replace(value.period, start=date(2026,1,1), end=date(2026,12,31)))
    return replace(value, purchased_heat=(line,), source_states=(*value.source_states,
        EmissionSourceState(SOURCE_PURCHASED_HEAT, EmissionSourceStatus.INVOLVED)))


class HeatRuntimeTests(unittest.TestCase):
    def setUp(self):
        from tests.carbon_national_fixture import HEAT_SCOPES, patch_carbon_factors

        self.enterContext(patch_carbon_factors(*HEAT_SCOPES))
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        catalog = build_catalog_database(DEFAULT_SOURCE_PATH, self.root / "catalog.sqlite")
        self.resolver = create_g06_parameter_resolver(SQLiteCatalogRepository(catalog))
        self.calc = CarbonMaterialCalculator(parameter_resolver=self.resolver)
        self.records = InMemoryRecordRepository()
        self.formal = CarbonAccountingUseCase(self.calc, self.records)
        self.original_fuel = self.calc.calculate(fuel_input()).result.total_amount

    def tearDown(self):
        self.directory.cleanup()

    def test_projection_rejects_crlf_source_instead_of_normalizing_hash(self):
        from scripts.project_heat_rules import ADOPTION_PATH, ROOT, projected_heat_bytes
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / ADOPTION_PATH
            target.parent.mkdir(parents=True)
            source = (ROOT / ADOPTION_PATH).read_bytes()
            self.assertNotIn(b"\r", source)
            target.write_bytes(source.replace(b"\n", b"\r\n"))
            with self.assertRaisesRegex(ValueError, "LF"):
                projected_heat_bytes(root)

    def test_same_resolver_selection_qualification_value_and_snapshot(self):
        verify_heat_projection()
        original = self.resolver.resolve
        contexts = []
        def resolve(context):
            contexts.append(context)
            return original(context)
        with (
            patch.object(self.resolver, "resolve", side_effect=resolve),
            patch("packages.standards.carbon_material_steam_if97.evaluate_if97_steam",
                  side_effect=AssertionError("已知焓值不得调用 IF97")),
            forbid_old_steam_tables(),
        ):
            outcome = self.formal.calculate(input_with(heat(pressure_mpa="999")))
        self.assertTrue(outcome.successful, outcome.problems)
        # Independent arithmetic: 1t * 2800kJ/kg = 2.8GJ; 2.8*.14=.392.
        heat_lines = [x for x in outcome.result.lines if x.emission_source_id == SOURCE_PURCHASED_HEAT]
        self.assertEqual([x.amount for x in heat_lines], [Decimal("0.392")])
        self.assertEqual(outcome.result.total_amount, self.calc.policy.add(self.original_fuel, Decimal("0.392")))
        heat_contexts = [x for x in contexts if x.parameter_id == "heat_emission_factor_default"]
        self.assertEqual(len(heat_contexts), 1)
        snapshots = [x for x in outcome.parameter_snapshots if x.parameter_id == "heat_emission_factor_default"]
        self.assertEqual(len(snapshots), 1)
        self.assertEqual(snapshots[0].value_used, Decimal("0.14"))
        trace = json.loads(outcome.evidence.trace_snapshot_json)
        self.assertIn("CAR-HEAT-KNOWN-017.1", json.dumps(trace))
        self.assertNotIn("STANDARD_TABLE", json.dumps(trace))

    def test_internal_already_counted_preserves_actual_fuel_without_heat_values(self):
        line = heat(amount=None, enthalpy=None, manual_enthalpy=False,
                    source_boundary="INSIDE_ENTERPRISE", fuel_emissions_accounted=True,
                    factor_mode=HeatFactorMode.MEASURED)
        with patch.object(self.calc, "_enthalpy", side_effect=AssertionError("not applicable")), patch.object(self.calc, "_heat_factor", side_effect=AssertionError("not applicable")):
            outcome = self.formal.calculate(input_with(line))
        self.assertTrue(outcome.successful, outcome.problems)
        self.assertEqual(outcome.result.total_amount, self.original_fuel)
        self.assertFalse(any(x.emission_source_id == SOURCE_PURCHASED_HEAT for x in outcome.result.lines))
        self.assertTrue(any(p.code == "CAR-VAL-HEAT-INTERNAL-ACCOUNTED" for p in outcome.problems))

    def test_unknown_or_conflicting_boundary_produces_no_record(self):
        for boundary, accounted in (("UNCONFIRMED", None), ("INSIDE_ENTERPRISE", False),
                                    ("INSIDE_ENTERPRISE", None), ("OUTSIDE_ENTERPRISE", True)):
            with self.subTest(boundary=boundary, accounted=accounted):
                result = self.formal.calculate(input_with(heat(source_boundary=boundary, fuel_emissions_accounted=accounted)))
                self.assertFalse(result.successful)
                self.assertTrue(any(p.code == "CAR-VAL-HEAT-BOUNDARY" for p in result.problems))
        self.assertEqual(len(self.records.list_all()), 0)

    def test_measured_blank_invalid_and_zero_never_fall_back(self):
        for value in (None, "-1"):
            line = heat(factor_mode=HeatFactorMode.MEASURED,
                        factor=None if value is None else parameter("heat_measured", value, "tCO2/GJ"))
            with patch.object(self.resolver, "resolve", side_effect=AssertionError("no default fallback")):
                result = self.formal.calculate(input_with(line))
            self.assertFalse(result.successful, result.problems)
        line = heat(factor_mode=HeatFactorMode.MEASURED, factor=parameter("heat_measured", "0", "tCO2/GJ"))
        with patch.object(self.resolver, "resolve", side_effect=AssertionError("no default fallback")):
            result = self.formal.calculate(input_with(line))
        self.assertTrue(result.successful, result.problems)
        self.assertEqual(result.result.total_amount, self.original_fuel)
        self.assertTrue(any(p.code == "CAR-VAL-FACTOR-SOURCE" for p in result.problems))

    def test_known_nonpositive_warning_freezes_original_and_adopted_values(self):
        for raw in ("0", "-1"):
            with (
                self.subTest(raw=raw),
                patch("packages.standards.carbon_material_steam_if97.evaluate_if97_steam",
                      side_effect=AssertionError("已知焓值不得调用 IF97")),
                forbid_old_steam_tables(),
            ):
                outcome = self.formal.calculate(input_with(heat(enthalpy=raw)))
                self.assertTrue(outcome.successful, outcome.problems)
                warning = next(p for p in outcome.problems if p.code == "CAR-VAL-STEAM-MANUAL-RANGE")
                self.assertEqual(warning.level.value, "WARNING")
                self.assertEqual(json.loads(outcome.evidence.raw_input_snapshot_json)["purchased_heat"][0]["enthalpy"]["value"], raw)
                trace = json.loads(outcome.evidence.trace_snapshot_json)
                self.assertIn("CAR-HEAT-KNOWN-017.1", json.dumps(trace))
                def metadata_values(node):
                    if isinstance(node, dict):
                        for key, value in node.items():
                            if key == "enthalpy_used_kj_per_kg": yield value
                            yield from metadata_values(value)
                    elif isinstance(node, list):
                        if len(node) == 2 and node[0] == "enthalpy_used_kj_per_kg": yield node[1]
                        for value in node: yield from metadata_values(value)
                self.assertIn(raw, list(metadata_values(trace)))
                heat_lines = [x for x in outcome.result.lines if x.emission_source_id == SOURCE_PURCHASED_HEAT]
                self.assertEqual(heat_lines[0].amount, self.calc.policy.multiply(Decimal(raw), Decimal(".00014")))
        self.assertEqual(len(self.records.list_all()), 2)

    def test_unverified_catalog_does_not_consume_same_numeric_value(self):
        from packages.core.parameter_resolution import ParameterResolver
        self.calc.parameter_resolver = ParameterResolver.with_default_g05_rules(self.resolver.repository)
        outcome = self.formal.calculate(input_with(heat()))
        self.assertFalse(outcome.successful)
        self.assertTrue(any(p.code == "CAR-VAL-HEAT-SOURCE-POLICY" for p in outcome.problems))
        self.assertEqual(len(self.records.list_all()), 0)

    def test_auto_no_old_table_and_known_missing_no_fallback(self):
        for line in (heat(enthalpy=None, manual_enthalpy=False, pressure_mpa="1000"),
                     heat(enthalpy=None, manual_enthalpy=True, pressure_mpa="1")):
            with forbid_old_steam_tables():
                result = self.formal.calculate(input_with(line))
            self.assertFalse(result.successful)
        self.assertEqual(len(self.records.list_all()), 0)

    def test_legacy_codec_read_preserves_unknown_boundary_and_known_value(self):
        value = input_with(heat())
        document = json.loads(encode_canonical_input(value))
        def strip(value):
            if isinstance(value, dict):
                if value.get("type") == "heat_input":
                    value["fields"].pop("source_boundary")
                    value["fields"].pop("fuel_emissions_accounted")
                for child in value.values(): strip(child)
            elif isinstance(value, list):
                for child in value: strip(child)
        strip(document)
        for version in (1,2,3,4):
            document["version"] = version
            document["value"]["fields"].pop("external_co2", None)
            old = decode_canonical_input(json.dumps(document))
            self.assertEqual(old.purchased_heat[0].source_boundary, "UNCONFIRMED")
            self.assertEqual(old.purchased_heat[0].enthalpy.value, Decimal("2800"))
            self.assertEqual(decode_canonical_input(encode_canonical_input(old)), old)
            self.assertFalse(self.formal.calculate(old).successful)


    def test_retired_heat_sources_cannot_be_used_in_new_accounting(self):
        from tests.carbon_national_fixture import patch_carbon_factors
        self.enterContext(patch_carbon_factors())
        blocked = self.formal.calculate(self.historical_c3_input())
        self.assertFalse(blocked.successful)
        self.assertTrue(any(problem.code == "CAR-VAL-HEAT-SOURCE-POLICY" for problem in blocked.problems))
        self.assertFalse(any(s.parameter_id == "heat_emission_factor_default" for s in blocked.parameter_snapshots))
        self.assertEqual(self.records.list_all(), ())

    def historical_c3_input(self):
        value = input_with(heat())
        return replace(value, period=replace(value.period, start=date(2024, 1, 1), end=date(2024, 12, 31)))

    def test_historical_c3_binding_defects_block_field_qualification(self):
        catalog = SQLiteCatalogRepository(self.root / "catalog.sqlite")
        factor_id = "heat_default_gbt32151_34_c3"
        binding_id = "binding-heat_default_gbt32151_34_c3"
        context = ParameterResolutionContext(
            parameter_id="heat_emission_factor_default",
            standard_id=STANDARD_ID,
            subject_id="purchased_heat",
            parameter_type=ParameterType.HEAT_EMISSION_FACTOR,
            accounting_period=self.historical_c3_input().period,
            confirmed_factor_id=factor_id,
            confirmation_reason="验证历史 C.3 绑定",
        )
        resolver = retired_catalog_resolver(catalog)
        control = resolver.resolve(context)
        self.assertEqual(control.recommended.factor_id, factor_id)
        self.assertEqual(control.recommended.factor.value, Decimal("0.11"))
        qualified = historical_heat_context(resolver, control, business_source="STANDARD_DEFAULT")
        self.assertEqual(qualified["binding_id"], binding_id)
        self.assertEqual(qualified["binding_status"], "VERIFIED")
        self.assertEqual(evaluate_heat_factor(qualified)["status"], "READY")

        bindings = catalog.list_reference_data_bindings()
        self.assertEqual(sum(item.binding_id == binding_id for item in bindings), 1)

        for change in ({"source_table_id": "tab-32150-756-757"}, {"asset_id": "missing-asset"},
                       {"valid_from": date(2025, 3, 1)}, {"binding_id": "unapproved-c3-copy"}):
            with self.subTest(change=change):
                with patch.object(catalog, "list_reference_data_bindings", return_value=tuple(
                    replace(item, **change) if item.binding_id == binding_id else item
                    for item in bindings
                )):
                    resolver = retired_catalog_resolver(catalog)
                    selected = resolver.resolve(context)
                    self.assertEqual(selected.recommended.factor_id, factor_id)
                    rejected = historical_heat_context(resolver, selected, business_source="STANDARD_DEFAULT")
                self.assertEqual(rejected["binding_status"], "ABSENT")
                self.assertEqual(evaluate_heat_factor(rejected)["status"], "BLOCKED")


    def test_auto_unit_normalization_actual_working_lexemes_and_ambient_independence(self):
        from decimal import localcontext
        from packages.standards.carbon_material import SteamKind
        values=[]
        for ambient in (6,17,60):
            for pressure,temperature in ((InputValue(".0035","MPa"),InputValue("26.85","C")),
                                         (InputValue("3500","Pa"),InputValue("300","K"))):
                with localcontext() as context:
                    context.prec=ambient
                    outcome=self.formal.calculate(input_with(heat(enthalpy=None,manual_enthalpy=False,
                        steam_kind=SteamKind.SUPERHEATED,pressure_mpa=pressure,temperature_c=temperature)))
                self.assertTrue(outcome.successful,outcome.problems)
                trace=next(t for t in outcome.traces if t.source_id==SOURCE_PURCHASED_HEAT)
                metadata=dict(trace.provenance)
                adopted=dict((name,value) for name,value,_ in trace.variables)["HM"]
                self.assertEqual(metadata["property_working_pressure_pa_lexeme"],"3500.0")
                self.assertEqual(metadata["property_working_temperature_k_lexeme"],"300.0")
                self.assertEqual(self.calc.policy.divide(Decimal(metadata["property_library_output_j_per_kg_lexeme"]),Decimal("1000")),adopted)
                self.assertNotEqual(metadata["property_numeric_profile_id"],metadata["numeric_profile_id"])
                self.assertEqual(metadata["property_implementation_version"],"8.0.0")
                self.assertIn("numpy",metadata["property_dependency_versions"])
                values.append((outcome.result.total_amount,adopted))
        self.assertTrue(all(x==values[0] for x in values))

    def test_working_boundary_collapse_creates_no_record_and_known_is_independent(self):
        from packages.standards.carbon_material import SteamKind
        raw = "22.06399999999999999999999999999999999999"
        for pressure in (InputValue(raw, "MPa"), InputValue("22063999.99999999999999999999999999999999", "Pa")):
            original = input_with(heat(enthalpy=None, manual_enthalpy=False, pressure_mpa=pressure))
            outcome = self.formal.calculate(original)
            self.assertFalse(outcome.successful)
            self.assertEqual(outcome.input.purchased_heat[0].pressure_mpa, pressure)
            self.assertTrue(any("22064000.0" in p.message for p in outcome.problems))
            self.assertEqual(len(self.records.list_all()), 0)
        with patch("packages.standards.carbon_material_steam_if97._runtime", side_effect=AssertionError("known independent")):
            known = self.formal.calculate(input_with(heat(pressure_mpa=raw)))
        self.assertTrue(known.successful, known.problems)
        self.assertEqual(known.result.total_amount, self.calc.policy.add(self.original_fuel, Decimal(".392")))
        self.assertEqual(len(self.records.list_all()), 1)

    def test_failed_auto_dependency_cannot_block_independent_known_or_fall_back(self):
        from packages.core.errors import DomainValidationError
        from packages.standards.carbon_material import SteamKind
        with (
            patch("packages.standards.carbon_material_steam_if97._runtime",
                  side_effect=DomainValidationError("synthetic unavailable")),
            forbid_old_steam_tables(),
        ):
            bad=self.formal.calculate(input_with(heat(enthalpy=None,manual_enthalpy=False,pressure_mpa=".0035",temperature_c="26.85",steam_kind=SteamKind.SUPERHEATED)))
            self.assertFalse(bad.successful)
            self.assertEqual(len(self.records.list_all()),0)
            known=self.formal.calculate(input_with(heat(pressure_mpa="999")))
            self.assertTrue(known.successful,known.problems)
            self.assertEqual(len(self.records.list_all()),1)
