"""Acceptance for independently composed production-standard hosts."""
from __future__ import annotations

import json
import socket
import subprocess
import sys
import tempfile
import unittest
from hashlib import sha256
from dataclasses import replace
from datetime import date
from decimal import Decimal
from importlib.abc import MetaPathFinder
from pathlib import Path


class IndependentImports(MetaPathFinder):
    shared_application = {
        "standard_registry", "standard_profiles", "catalog_queries", "catalog_binding", "canonical_input_codec",
        "canonical_input_errors", "canonical_input_json", "enterprise_history", "formal_accounting",
        "project_workspaces", "project_payload_codec", "reporting", "reporting.model", "reporting.service",
        "reporting.supplementary", "reporting.types", "reporting.tables",
    }
    shared_domain = {"catalog", "steam_if97", "national_default_factors"}
    selected_application = {
        "carbon-material": {
            "carbon_accounting", "carbon_material_implementation", "carbon_material_input_codec", "source_display",
            "reporting.carbon_material_model", "reporting.appendix_b", "reporting.software_supplement",
            "reporting.carbon_source_labels", "reporting.numeric_display",
        },
        "building-gypsum": {"building_gypsum_implementation", "enterprise_accounting",
                            "industry_review", "reporting.industry_display", "reporting.annual_sources",
                            "reporting.annual_format", "reporting.industry_annex"},
    }
    gypsum_domain = {
        "building_gypsum", "industry_additive_enterprise", "industry_annual_energy",
        "industry_enterprise_rows", "industry_formula", "industry_input_values",
        "industry_output_identity", "industry_reported_items", "industry_thermal", "industry_factor_policy",
        "industry_electricity_scope",
    }

    def __init__(self, profile):
        self.profile = profile

    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in {"PySide6", "openpyxl", "docx", "requests", "httpx"}:
            raise AssertionError(f"GUI, Office or network adapter loaded: {fullname}")
        if fullname in {"packages.ui", "packages.excel"} or fullname.startswith(("packages.ui.", "packages.excel.", "apps.")):
            raise AssertionError(f"Desktop or Office adapter loaded: {fullname}")
        if fullname.startswith("packages.application."):
            name = fullname.removeprefix("packages.application.")
            if name not in self.shared_application | self.selected_application[self.profile]:
                raise AssertionError(f"Unselected application implementation loaded: {fullname}")
        if fullname.startswith("packages.standards."):
            name = fullname.removeprefix("packages.standards.")
            if name not in self.shared_domain:
                if self.profile == "carbon-material":
                    allowed = name.startswith("carbon_material") or name in {"_numeric_authority", "g05_rule_catalog"}
                else:
                    allowed = name in self.gypsum_domain
                if not allowed:
                    raise AssertionError(f"Unselected domain implementation loaded: {fullname}")


def _network_disabled(*args, **kwargs):
    raise AssertionError("Network access attempted during offline accounting")


def _run_phase(profile, phase, folder):
    sys.meta_path.insert(0, IndependentImports(profile))
    socket.socket = _network_disabled
    socket.create_connection = _network_disabled
    socket.getaddrinfo = _network_disabled

    from packages.application.canonical_input_codec import encode_canonical_input
    from packages.application.project_workspaces import (
        InputDraft, ProjectWorkspaceRepositoryError, ProjectWorkspaceService,
    )
    from packages.application.reporting.service import build_saved_record_report
    from packages.application.standard_profiles import (
        BUILDING_GYPSUM_IDENTITY, CARBON_MATERIAL_IDENTITY, standard_registry_for_profile,
    )
    from packages.application.standard_registry import OfflineCapability, StandardRuntime
    from packages.persistence import SQLiteProjectWorkspaceRepository, SQLiteRecordRepository
    from packages.persistence.catalog_queries_factory import create_catalog_query_service

    carbon = profile == "carbon-material"
    identity, other = ((CARBON_MATERIAL_IDENTITY, BUILDING_GYPSUM_IDENTITY) if carbon
                       else (BUILDING_GYPSUM_IDENTITY, CARBON_MATERIAL_IDENTITY))
    registry = standard_registry_for_profile(profile)
    assert [item.identity for item in registry.implementations] == [identity]
    assert not registry.supports(*other)
    assert not registry.supports(identity[0], "2099")
    catalog = create_catalog_query_service(folder / "catalog.sqlite", standard_registry=registry)
    assert catalog.has_data
    records = SQLiteRecordRepository(folder / "records.sqlite")
    projects = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(
        folder / "projects.sqlite", standard_registry=registry,
    ))
    runtime = StandardRuntime(catalog, records, registry=registry)
    assert runtime.supports(*identity, OfflineCapability.LOCAL_DRAFT)
    assert not runtime.supports(*other, OfflineCapability.FORMAL)
    assert not runtime.supports(identity[0], "2099", OfflineCapability.FORMAL)
    with unittest.TestCase().assertRaises(ValueError):
        runtime.services(identity[0], "2099")
    if not carbon:
        from packages.application.industry_review import formulas_for

        assert "heat_in" in {formula.key for formula in formulas_for(identity[0])}

    if phase == "draft":
        workspace = projects.new_workspace(standard_id=identity[0], standard_version=identity[1])
        unit = workspace.units[0]
        if carbon:
            unit = replace(unit, portable_draft=InputDraft(1, {
                "structure": {}, "values": {"enterprise_name": "离线炭素厂", "purchased_power": "10."},
            }))
        else:
            unit = replace(unit, canonical_input=_gypsum_input(unit.unit_id, "12", complete=False))
        projects.save(replace(workspace, units=(unit,)))
        print(json.dumps({"project": workspace.project_id}))
        return

    workspace, = projects.list_all()
    assert workspace.standard_identity == identity
    assert not workspace.units[0].form_state
    if (folder / "other-project.txt").exists():
        with unittest.TestCase().assertRaises(ProjectWorkspaceRepositoryError):
            projects.get((folder / "other-project.txt").read_text(encoding="utf-8"))
    unit = workspace.units[0]
    expected_total = "4.2170" if carbon else "6.20"

    if phase == "formal":
        existing = records.list_all()
        assert all(record.standard_id == other[0] for record in existing)
        _, formal, preview = runtime.services(*identity)
        if carbon:
            assert unit.portable_draft.payload["values"] == {
                "enterprise_name": "离线炭素厂", "purchased_power": "10.",
            }
            assert unit.canonical_input is None
            value = _carbon_input(unit.unit_id, "10")
        else:
            assert unit.canonical_input.unpack()["header"]["year"] == "20"
            assert formal.calculate(unit.canonical_input).blocked
            value = _gypsum_input(unit.unit_id, "12")
        saved = projects.save(replace(workspace, units=(replace(unit, canonical_input=value),)))
        source = projects.get(saved.project_id).units[0].canonical_input
        assert source == value
        trial = preview.calculate(source)
        assert trial.successful, trial.problems
        assert trial.record is None
        assert records.list_all() == existing
        assert trial.result.total_amount == Decimal(expected_total), trial.result.total_amount
        outcome = formal.calculate(source)
        assert outcome.successful, outcome.problems
        assert outcome.record.standard_version == identity[1]
        record = outcome.record
        encoded = encode_canonical_input(source, standard_registry=registry, expected_standard=identity)
        linked = projects.with_record_link(
            saved, unit.unit_id, record.record_id,
            result_snapshot={"total_amount": expected_total}, input_fingerprint=sha256(encoded.encode("utf-8")).hexdigest(),
        )
        projects.save_after_record(linked, record.record_id)
        print(json.dumps({"record": record.record_id, "total": expected_total}))
        return

    first_id, = unit.record_ids
    first = records.get(first_id)
    assert first.standard_id == identity[0] and first.standard_version == identity[1]
    assert first.calculation_result.total_amount == Decimal(expected_total)
    assert first.parameter_snapshots
    snapshots = {key: method(first_id) for key, method in {
        "input": records.get_raw_input_snapshot, "rules": records.get_effective_rule_set,
        "trace": records.get_trace_snapshot, "provenance": records.get_provenance_snapshot,
    }.items()}
    assert all(snapshots.values())
    amount = "20"
    edited = _carbon_input(unit.unit_id, amount) if carbon else _gypsum_input(unit.unit_id, amount)
    saved = projects.save(replace(workspace, units=(replace(unit, canonical_input=edited),)))
    calculator, formal, _ = runtime.services(*identity)
    outcome = formal.calculate(saved.units[0].canonical_input)
    assert outcome.successful, outcome.problems
    assert outcome.record.record_id != first_id
    assert sum(item.standard_id == identity[0] for item in records.list_all()) == 2
    assert outcome.record.calculation_result.total_amount == Decimal("8.4340" if carbon else "7.00")
    assert records.get(first_id) == first
    assert snapshots == {
        "input": records.get_raw_input_snapshot(first_id), "rules": records.get_effective_rule_set(first_id),
        "trace": records.get_trace_snapshot(first_id), "provenance": records.get_provenance_snapshot(first_id),
    }
    calculator.calculate = _network_disabled  # Rendering must read frozen records only.
    model = build_saved_record_report(records, first, standard_registry=registry)
    assert model.record_id == first_id
    print(json.dumps({"original_record": first_id, "new_record": outcome.record.record_id, "total": expected_total}))


def _carbon_input(unit_id, amount):
    from packages.core import (
        AccountingPeriod, ElectricityAcquisitionMode, ElectricityAttribute,
        ElectricityConsumptionDetail, PeriodType,
    )
    from packages.standards.carbon_material import CarbonMaterialInput, STANDARD_ID
    from packages.core.parameter_resolution import UserProvidedParameterValue

    period = AccountingPeriod(PeriodType.ANNUAL, date(2025, 1, 1), date(2025, 12, 31))
    electricity = ElectricityConsumptionDetail(
        detail_id="power.1", enterprise_id="enterprise.offline", standard_id=STANDARD_ID,
        accounting_period=period, electricity_amount=amount, electricity_unit="MWh",
        acquisition_mode=ElectricityAcquisitionMode.PURCHASED, attribute=ElectricityAttribute.ORDINARY,
        factor_override=UserProvidedParameterValue("0.4217", "tCO₂/MWh", "独立宿主合成取值依据"),
    )
    return CarbonMaterialInput(
        input_id=unit_id, enterprise_id="enterprise.offline", enterprise_name="离线炭素厂",
        period=period, boundary_confirmed=True, electricity_details=(electricity,),
    )


def _gypsum_input(unit_id, amount, complete=True):
    from packages.application.enterprise_accounting import EnterpriseInput
    from packages.application.standard_profiles import BUILDING_GYPSUM_IDENTITY

    return EnterpriseInput.make(
        BUILDING_GYPSUM_IDENTITY[0], unit_id,
        {"year": "2026" if complete else "20", "scope_confirmed": complete, "enterprise_name": "离线石膏厂"},
        {"verified_components": [{"fuel": "5", "fuel_factor_basis": "核算报告：合成燃料报告｜第1行｜合成因子及计量记录"}],
         "heat_in": [{"amount": amount, "factor": "0.1", "factor_factor_basis": "实测：合成供热检测报告"}]},
    )


class IndependentHostTests(unittest.TestCase):
    def test_production_hosts_complete_the_offline_chain_in_new_processes(self):
        from packages.persistence import build_catalog_database

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            build_catalog_database(output_path=folder / "catalog.sqlite")

            def invoke(profile, phase):
                result = subprocess.run(
                    [sys.executable, "-S", "-m", "tests.test_independent_hosts", profile, phase, directory],
                    cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=30,
                )
                self.assertEqual(result.returncode, 0, f"{profile} / {phase}\n{result.stdout}\n{result.stderr}")
                return json.loads(result.stdout)

            carbon = invoke("carbon-material", "draft")
            gypsum = invoke("building-gypsum", "draft")
            for profile, expected, other in (("carbon-material", "4.2170", gypsum),
                                             ("building-gypsum", "6.20", carbon)):
                with self.subTest(profile=profile):
                    (folder / "other-project.txt").write_text(other["project"], encoding="utf-8")
                    formal = invoke(profile, "formal")
                    self.assertEqual(formal["total"], expected)
                    history = invoke(profile, "history")
                    self.assertEqual(history["total"], expected)
                    self.assertEqual(history["original_record"], formal["record"])
                    self.assertNotEqual(history["new_record"], formal["record"])


if __name__ == "__main__":
    _run_phase(sys.argv[1], sys.argv[2], Path(sys.argv[3]))
