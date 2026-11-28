from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from packages.application.enterprise_accounting import EnterpriseInput
from packages.application.formal_accounting import RecordPersistenceError
from packages.application.project_workspaces import (
    InputDraft,
    ProjectRecordAssociationError,
    ProjectWorkspaceRepositoryError,
    ProjectWorkspaceService,
)
from packages.application.standard_profiles import standard_registry_for_profile
from packages.application.standard_registry import (
    OfflineCapability,
    OfflineEdition,
    StandardImplementation,
    StandardRegistry,
    StandardRuntime,
    default_standard_registry,
)
from packages.core.models import AccountingInput, AccountingPeriod, CalculationResult, PeriodType
from packages.persistence.projects_repository import SQLiteProjectWorkspaceRepository
from packages.persistence.records_repository import SQLiteRecordRepository


STANDARD_ID = "test.measurement"
PERIOD = AccountingPeriod(PeriodType.ANNUAL, date(2025, 1, 1), date(2025, 12, 31))
CALCULATED_AT = datetime(2026, 1, 1, tzinfo=timezone.utc)


@dataclass(frozen=True)
class Measurement:
    specimen: str
    reading: str


class MeasurementCodec:
    CANONICAL_INPUT_CODEC_VERSION = 1

    @staticmethod
    def encode_canonical_input(value):
        return json.dumps({"specimen": value.specimen, "reading": value.reading})

    @staticmethod
    def decode_canonical_input(text):
        return Measurement(**json.loads(text))


@dataclass(frozen=True)
class MeasurementOutcome:
    result: CalculationResult | None
    evidence: object | None
    algorithm_version: str = "test.measurement.v1"
    record: object | None = None
    problems: tuple = ()
    parameter_snapshots: tuple = ()

    @property
    def blocked(self):
        return self.result is None

    @property
    def successful(self):
        return not self.blocked


class MeasurementCalculator:
    def __init__(self, version):
        self.version = version

    def calculate(self, value, *, calculated_at=None):
        if not value.reading:
            return MeasurementOutcome(None, None)
        snapshot = AccountingInput("measurement.001", STANDARD_ID, PERIOD)
        result = CalculationResult(
            "measurement.result.001", STANDARD_ID, "test.measurement.v1", (),
            value.reading, "t", calculated_at or CALCULATED_AT,
        )
        evidence = SimpleNamespace(
            input_snapshot=snapshot,
            standard_version=self.version,
            effective_rule_ids=("test.reading",),
            raw_input_snapshot_json=MeasurementCodec.encode_canonical_input(value),
            trace_snapshot_json="{}",
            provenance_snapshot_json="{}",
            reporting_snapshot_json='{"section":"frozen"}',
            report_qualification_json="{}",
        )
        return MeasurementOutcome(result, evidence)


def implementation(version):
    return StandardImplementation(
        STANDARD_ID, version, "测试测量", "test_measurement",
        calculator_factory=lambda catalog: MeasurementCalculator(version),
        excel_factory=lambda catalog, preview: preview,
        report_factory=lambda record, raw, *args, **kwargs: raw["specimen"],
        accepts_input=lambda value: isinstance(value, Measurement),
        input_codec_factory=MeasurementCodec,
        draft_versions=(1,),
        offline_capabilities=(
            (OfflineEdition.DESKTOP_FULL, frozenset(OfflineCapability)),
            (OfflineEdition.MOBILE_LITE, frozenset({
                OfflineCapability.DRAFT, OfflineCapability.PREVIEW, OfflineCapability.FORMAL,
            })),
            (OfflineEdition.MINI_LITE, frozenset({OfflineCapability.DRAFT})),
        ),
    )


class OfflineStandardDispatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.first = implementation("one")
        self.second = implementation("two")
        self.registry = StandardRegistry((self.first, self.second))
        self.records = SQLiteRecordRepository(self.root / "records.sqlite")
        self.projects_path = self.root / "projects.sqlite"
        self.projects = self.open_projects()

    def open_projects(self):
        return SQLiteProjectWorkspaceRepository(self.projects_path, standard_registry=self.registry)

    def workspace(self):
        return ProjectWorkspaceService.new_workspace(
            "测试项目", standard_id=STANDARD_ID, standard_version="two",
        )

    def test_registered_standard_survives_draft_and_canonical_restart_then_appends_records(self):
        from packages.application.reporting.service import build_saved_record_report

        workspace = self.workspace()
        draft = InputDraft(1, {"specimen": "样本甲", "reading": "3."})
        unit = replace(workspace.units[0], portable_draft=draft)
        workspace = self.projects.save(replace(workspace, units=(unit,)))
        fresh_projects = self.open_projects()
        loaded = fresh_projects.get(workspace.project_id)
        self.assertEqual(loaded.standard_identity, (STANDARD_ID, "two"))
        self.assertEqual(loaded.units[0].portable_draft, draft)
        self.assertEqual(loaded.units[0].form_state, {})
        self.assertIsNone(loaded.units[0].canonical_input)
        self.assertEqual(self.records.list_all(), ())

        measurement = Measurement("样本甲", "3.00")
        loaded = fresh_projects.save(replace(loaded, units=(replace(unit, canonical_input=measurement),)))
        restored = self.open_projects().get(loaded.project_id)
        self.assertEqual(restored.units[0].canonical_input, measurement)
        runtime = StandardRuntime(None, self.records, registry=self.registry)
        with self.assertRaises(ValueError):
            runtime.services(STANDARD_ID)
        _, formal, preview = runtime.services(*restored.standard_identity)
        self.assertIs(runtime.excel(*restored.standard_identity), preview)
        self.assertIsNone(preview.calculate(measurement).record)
        self.assertIsNone(formal.calculate(Measurement("样本甲", "")).record)
        self.assertEqual(self.records.list_all(), ())

        first = formal.calculate(restored.units[0].canonical_input)
        second = formal.calculate(restored.units[0].canonical_input)
        self.assertNotEqual(first.record.record_id, second.record.record_id)
        self.assertEqual(len(self.records.list_all()), 2)
        saved_record = self.records.get(first.record.record_id)
        self.assertEqual(saved_record.standard_version, "two")
        self.assertEqual(str(saved_record.calculation_result.total_amount), "3.00")
        self.assertEqual(build_saved_record_report(self.records, saved_record, standard_registry=self.registry), "样本甲")

        linked = replace(restored.units[0], record_ids=(first.record.record_id,))
        self.projects.save_after_record(replace(restored, units=(linked,)), first.record.record_id)
        self.assertEqual(self.open_projects().get(restored.project_id).units[0].record_ids, (first.record.record_id,))

    def test_identity_mismatch_never_reassigns_canonical_input_or_formal_record(self):
        workspace = self.workspace()
        unit = replace(workspace.units[0], canonical_input=Measurement("甲", "0"))
        workspace = self.projects.save(replace(workspace, units=(unit,)))
        with self.assertRaises(ProjectWorkspaceRepositoryError):
            self.projects.save(replace(workspace, standard_version="one"))
        with closing(sqlite3.connect(self.projects_path)) as connection, connection:
            body = connection.execute("SELECT canonical_input_json FROM accounting_units").fetchone()[0]
            malformed = dict(json.loads(body), standard_version="one")
            connection.execute("UPDATE accounting_units SET canonical_input_json=?", (json.dumps(malformed),))
        with self.assertRaises(ProjectWorkspaceRepositoryError):
            self.projects.get(workspace.project_id)

        broken = replace(self.second, calculator_factory=lambda catalog: MeasurementCalculator("one"))
        runtime = StandardRuntime(None, self.records, registry=StandardRegistry((broken,)))
        with self.assertRaises(RecordPersistenceError):
            runtime.services(*broken.identity)[1].calculate(unit.canonical_input)
        self.assertEqual(self.records.list_all(), ())

    def test_unavailable_projects_and_pending_links_survive_an_installation_with_fewer_versions(self):
        available = self.projects.save(replace(self.workspace(), standard_version="one"))
        unseen = self.workspace()
        unit = replace(
            unseen.units[0],
            portable_draft=InputDraft(1, {"specimen": "unseen", "reading": "1."}),
            canonical_input=Measurement("unseen", "1.0"),
        )
        unseen = self.projects.save(replace(unseen, units=(unit,)))
        record_id = "record.pending.mock"
        with (
            patch.object(self.projects, "_save", side_effect=ProjectWorkspaceRepositoryError("interrupted")),
            self.assertRaises(ProjectRecordAssociationError),
        ):
            link = replace(unit, record_ids=(record_id,))
            self.projects.save_after_record(replace(unseen, units=(link,)), record_id)

        partial = SQLiteProjectWorkspaceRepository(
            self.projects_path, standard_registry=StandardRegistry((self.first,)),
        )
        self.assertEqual(partial.list_all(), (available,))
        with self.assertRaises(ProjectWorkspaceRepositoryError):
            partial.get(unseen.project_id)
        with closing(sqlite3.connect(self.projects_path)) as connection:
            self.assertEqual(
                connection.execute("SELECT record_id FROM pending_record_links").fetchall(),
                [(record_id,)],
            )
        restored = self.open_projects().get(unseen.project_id)
        self.assertEqual(restored.units[0].canonical_input, unit.canonical_input)
        self.assertEqual(restored.units[0].portable_draft, unit.portable_draft)
        self.assertEqual(restored.units[0].record_ids, (record_id,))
        with closing(sqlite3.connect(self.projects_path)) as connection:
            self.assertEqual(connection.execute("SELECT record_id FROM pending_record_links").fetchall(), [])

    def test_unknown_business_draft_version_is_rejected_on_write_and_read(self):
        draft = InputDraft(1, {"specimen": "样本甲", "reading": "3."})
        workspace = self.workspace()
        unit = replace(workspace.units[0], portable_draft=draft)
        saved = self.projects.save(replace(workspace, units=(unit,)))
        unsupported = replace(unit, portable_draft=replace(draft, version=2))
        with self.assertRaises(ProjectWorkspaceRepositoryError):
            self.projects.save(replace(saved, units=(unsupported,)))
        self.assertEqual(self.open_projects().get(saved.project_id).units[0].portable_draft, draft)

        with closing(sqlite3.connect(self.projects_path)) as connection, connection:
            unsupported_payload = json.dumps({"version": 2, "payload": draft.payload})
            connection.execute("UPDATE accounting_units SET portable_draft_json=?", (unsupported_payload,))
        with self.assertRaises(ProjectWorkspaceRepositoryError):
            self.open_projects().get(saved.project_id)
        with closing(sqlite3.connect(self.projects_path)) as connection:
            stored = connection.execute("SELECT portable_draft_json FROM accounting_units").fetchone()[0]
        self.assertEqual(stored, unsupported_payload)
        self.assertEqual(self.records.list_all(), ())

    def test_lite_capability_gates_native_adapters_and_draft_only_avoids_calculator(self):
        mobile = StandardRuntime(None, self.records, registry=self.registry, edition=OfflineEdition.MOBILE_LITE)
        self.assertTrue(mobile.services(*self.second.identity)[2].calculate(Measurement("甲", "1")).successful)
        with self.assertRaises(ValueError):
            mobile.excel(*self.second.identity)
        with self.assertRaises(ValueError):
            mobile.report(*self.second.identity)

        def unsupported_calculator(catalog):
            self.fail("Draft-only host constructed a calculator")

        registration = replace(self.second, calculator_factory=unsupported_calculator)
        mini = StandardRuntime(None, self.records, registry=StandardRegistry((registration,)), edition=OfflineEdition.MINI_LITE)
        self.assertTrue(mini.supports(*registration.identity, OfflineCapability.DRAFT))
        self.assertFalse(mini.supports(*registration.identity, OfflineCapability.FORMAL))
        self.assertEqual(mini.services(*registration.identity), (None, None, None))


class ProductionDraftCapabilitiesTests(unittest.TestCase):
    def test_windows_capabilities_match_the_registered_draft_paths(self):
        registry = default_standard_registry()
        self.assertEqual(len(registry.implementations), 52)
        for item in registry.implementations:
            with self.subTest(standard=item.identity):
                desktop = OfflineEdition.DESKTOP_FULL
                self.assertTrue(item.supports(desktop, OfflineCapability.LOCAL_DRAFT))
                carbon_material = item.identity == ("gbt_32151_34_2024", "2024")
                self.assertEqual(item.supports(desktop, OfflineCapability.DRAFT), carbon_material)
                self.assertEqual(item.draft_versions, (1,) if carbon_material else ())
                for edition in (OfflineEdition.MOBILE_LITE, OfflineEdition.MINI_LITE):
                    for capability in OfflineCapability:
                        self.assertFalse(item.supports(edition, capability))
        desktop_runtime = StandardRuntime(None, registry=registry)
        self.assertFalse(desktop_runtime.supports("gbt_32151_39_2025", "2099", OfflineCapability.LOCAL_DRAFT))

        for profile, expected in (("carbon-material", 1), ("building-gypsum", 1), ("full", 52)):
            with self.subTest(profile=profile):
                runtime = StandardRuntime(None, registry=standard_registry_for_profile(profile))
                supported = sum(
                    runtime.supports(*item.identity, OfflineCapability.LOCAL_DRAFT)
                    for item in runtime.registry.implementations
                )
                self.assertEqual(supported, expected)

    def test_annual_industry_legacy_codec_reopens_incomplete_business_values(self):
        registry = default_standard_registry()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            projects_path = root / "projects.sqlite"
            projects = SQLiteProjectWorkspaceRepository(projects_path, standard_registry=registry)
            expected = {}
            for item in registry.implementations:
                if item.supports(OfflineEdition.DESKTOP_FULL, OfflineCapability.DRAFT):
                    continue
                project = ProjectWorkspaceService.new_workspace(
                    "未完成年度草稿", standard_id=item.standard_id, standard_version=item.version,
                )
                header = {"enterprise_name": "未完成企业", "year": "20", "scope_confirmed": False}
                value = EnterpriseInput.make(item.standard_id, project.units[0].unit_id, header, {})
                unit = replace(project.units[0], canonical_input=value)
                projects.save(replace(project, units=(unit,)))
                expected[project.project_id] = item.identity, value

            self.assertEqual(len(expected), 51)
            reopened = SQLiteProjectWorkspaceRepository(projects_path, standard_registry=registry)
            for project_id, (identity, value) in expected.items():
                with self.subTest(standard=identity):
                    saved = reopened.get(project_id)
                    self.assertEqual(saved.standard_identity, identity)
                    self.assertEqual(saved.units[0].canonical_input, value)
                    self.assertIsNone(saved.units[0].portable_draft)
                    self.assertEqual(saved.units[0].record_ids, ())
            self.assertFalse((root / "records.sqlite").exists())


if __name__ == "__main__":
    unittest.main()
