from __future__ import annotations

from contextlib import closing
from dataclasses import replace
import multiprocessing
import sqlite3
from datetime import datetime, timezone
from shutil import copyfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from packages.application import (
    AccountingUnitType,
    AccountingUnitWorkspace,
    ProjectWorkspace,
    ProjectWorkspaceService,
)
from packages.application.project_workspaces import (
    ProjectRecordAssociationError,
    ProjectWorkspaceConflictError,
    ProjectWorkspaceReadOnlyError,
)
from packages.persistence import (
    MigrationError,
    MigrationRunner,
    ProjectWorkspaceRepositoryError,
    SQLiteProjectWorkspaceRepository,
    build_all_databases,
    initialize_database,
)


def _open_shared_projects(database, ready, results):
    connect = sqlite3.connect

    def traced_connect(*args, **kwargs):
        connection = connect(*args, **kwargs)

        def trace(statement):
            if statement.startswith("BEGIN"):
                ready.set()

        connection.set_trace_callback(trace)
        return connection

    try:
        with patch.object(sqlite3, "connect", traced_connect):
            projects = SQLiteProjectWorkspaceRepository(database).list_all()
        results.put((True, tuple(project.name for project in projects)))
    except Exception as exc:
        results.put((False, str(exc)))


class ProjectWorkspacePersistenceTests(unittest.TestCase):
    def test_two_processes_open_first_run_and_legacy_database(self) -> None:
        context = multiprocessing.get_context("spawn")
        for upgrade in (False, True):
            with self.subTest(upgrade=upgrade), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                database = root / "projects.sqlite"
                if upgrade:
                    legacy = root / "legacy" / "projects"
                    legacy.mkdir(parents=True)
                    for migration in MigrationRunner().discover("projects")[:3]:
                        copyfile(migration.path, legacy / migration.path.name)
                    initialize_database(database, "projects", runner=MigrationRunner(legacy.parent))
                    with closing(sqlite3.connect(database)) as connection, connection:
                        connection.execute("INSERT INTO projects VALUES ('p','旧项目','u','2026','2026')")
                        connection.execute(
                            "INSERT INTO accounting_units(unit_id,project_id,unit_name,unit_type,position,"
                            "form_state_json,record_ids_json) VALUES ('u','p','全厂','WHOLE_SITE',0,'{}','[]')"
                        )
                ready_events = [context.Event(), context.Event()]
                with closing(context.Queue()) as results:
                    workers = []
                    try:
                        # Hold a write reservation until both processes start their
                        # migration transaction, forcing them to contend for the same file.
                        with closing(sqlite3.connect(database)) as lock, lock:
                            lock.execute("BEGIN IMMEDIATE")
                            for ready in ready_events:
                                worker = context.Process(target=_open_shared_projects, args=(database, ready, results))
                                worker.start()
                                workers.append(worker)
                            self.assertTrue(all(ready.wait(10) for ready in ready_events))
                        expected_names = ("旧项目",) if upgrade else ()
                        for _ in workers:
                            self.assertEqual(results.get(timeout=15), (True, expected_names))
                    finally:
                        for worker in workers:
                            worker.join(timeout=5)
                            if worker.is_alive():
                                worker.terminate()
                                worker.join(timeout=5)
                            worker.close()
                with closing(sqlite3.connect(database)) as connection:
                    self.assertEqual(connection.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall(),
                                     [(1,), (2,), (3,), (4,), (5,), (6,)])
                    self.assertEqual(connection.execute("SELECT value FROM database_metadata WHERE key='schema_version'").fetchone(),
                                     ("006",))

    def test_pre_identity_industry_project_and_pending_record_link_recover(self) -> None:
        import json

        from packages.application.canonical_input_codec import encode_canonical_input
        from packages.application.enterprise_accounting import EnterpriseInput

        standard_id, version = "gbt_32151_2_2015", "2015"
        canonical = EnterpriseInput.make(standard_id, "unit.legacy", {}, {})
        envelope = encode_canonical_input(canonical)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            legacy_migrations = root / "migrations" / "projects"
            legacy_migrations.mkdir(parents=True)
            repository_migrations = Path(__file__).resolve().parents[1] / "migrations" / "projects"
            for migration in repository_migrations.glob("00[1-3]_*.sql"):
                copyfile(migration, legacy_migrations / migration.name)
            database = initialize_database(
                root / "projects.sqlite", "projects", app_version="1.1.0", data_version="not_applicable",
                deterministic=False, runner=MigrationRunner(legacy_migrations.parent),
            )
            with closing(sqlite3.connect(database)) as connection, connection:
                connection.execute(
                    "INSERT INTO projects(project_id,name,active_unit_id,created_at,updated_at) VALUES(?,?,?,?,?)",
                    ("project.legacy", "旧行业项目", "unit.legacy", "2026", "2026"),
                )
                connection.execute(
                    "INSERT INTO accounting_units(unit_id,project_id,unit_name,unit_type,position,"
                    "form_state_json,record_ids_json,canonical_input_json) VALUES(?,?,?,?,?,?,?,?)",
                    ("unit.legacy", "project.legacy", "全厂", AccountingUnitType.WHOLE_SITE.value, 0, "{}", "[]", envelope),
                )
                pending = {
                    "project_id": "project.legacy", "name": "旧行业项目", "active_unit_id": "unit.legacy",
                    "units": [{
                        "unit_id": "unit.legacy", "name": "全厂", "unit_type": AccountingUnitType.WHOLE_SITE.value,
                        "position": 0, "form_state": {}, "canonical_input": envelope,
                        "record_ids": ["record.legacy"],
                    }],
                }
                connection.execute(
                    "INSERT INTO pending_record_links(record_id,project_id,unit_id,workspace_json,created_at)"
                    " VALUES(?,?,?,?,?)",
                    ("record.legacy", "project.legacy", "unit.legacy", json.dumps(pending), "2026"),
                )
            repository = SQLiteProjectWorkspaceRepository(database)
            project = repository.get("project.legacy")
            self.assertEqual(project.standard_identity, (standard_id, version))
            self.assertEqual(project.units[0].canonical_input, canonical)
            self.assertEqual(project.units[0].record_ids, ("record.legacy",))
            self.assertEqual(repository.save(replace(project, name="更新旧项目")).revision, project.revision + 1)

    def test_stale_project_save_cannot_remove_new_record_association(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "projects.sqlite"
            service = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(database))
            other = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(database))
            initial = service.save(service.new_workspace("原项目"))
            stale = other.get(initial.project_id)
            assert stale is not None

            updated_unit = replace(initial.units[0], form_state={"input": "fresh"})
            linked = service.with_record_link(
                replace(initial, units=(updated_unit,)), initial.active_unit_id, "record.first",
                result_snapshot={"record_id": "record.first"}, input_fingerprint="first",
            )
            current = service.save_after_record(linked, "record.first")
            self.assertEqual(current.revision, initial.revision + 1)
            self.assertEqual(current.units[0].form_state, {"input": "fresh"})

            with self.assertRaises(ProjectWorkspaceConflictError):
                other.save(replace(stale, name="过期改名"))
            reloaded = other.get(initial.project_id)
            assert reloaded is not None
            renamed = other.save(replace(reloaded, name="重新打开后改名"))
            self.assertEqual(renamed.units[0].record_ids, ("record.first",))

            stale_link = service.with_record_link(
                stale, stale.active_unit_id, "record.second",
                result_snapshot={"record_id": "record.second"}, input_fingerprint="second",
            )
            merged = service.save_after_record(stale_link, "record.second")
            self.assertEqual(merged.name, renamed.name)
            self.assertEqual(merged.units[0].record_ids, ("record.first", "record.second"))
            self.assertEqual(merged.units[0].form_state, {"input": "fresh"})
            self.assertEqual(merged.units[0].result_snapshot, {"record_id": "record.second"})
            self.assertEqual(merged.revision, renamed.revision + 1)

    def test_stale_association_cannot_restore_deleted_project(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "projects.sqlite"
            service = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(database))
            initial = service.save(service.new_workspace())
            self.assertTrue(service.delete(initial.project_id))
            linked = service.with_record_link(
                initial, initial.active_unit_id, "record.kept",
                result_snapshot={"record_id": "record.kept"}, input_fingerprint="kept",
            )
            with self.assertRaises(ProjectRecordAssociationError) as failure:
                service.save_after_record(linked, "record.kept")
            self.assertTrue(failure.exception.recovery_pending)
            self.assertFalse(failure.exception.association_saved)
            self.assertTrue(failure.exception.target_unavailable)
            self.assertIsNone(SQLiteProjectWorkspaceRepository(database).get(initial.project_id))

    def test_project_updated_at_query_is_read_only_and_returns_aware_utc(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "projects.sqlite"
            service = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(database))
            workspace = service.new_workspace("近期企业项目")
            service.save(workspace)

            with closing(sqlite3.connect(database)) as connection:
                saved_text = connection.execute(
                    "SELECT updated_at FROM projects WHERE project_id=?",
                    (workspace.project_id,),
                ).fetchone()[0]

            timestamps = service.list_updated_at_by_project_id()
            self.assertEqual(tuple(timestamps), (workspace.project_id,))
            self.assertIs(timestamps[workspace.project_id].tzinfo, timezone.utc)
            self.assertEqual(
                timestamps[workspace.project_id],
                datetime.fromisoformat(saved_text).astimezone(timezone.utc),
            )

            with closing(sqlite3.connect(database)) as connection:
                after_text = connection.execute(
                    "SELECT updated_at FROM projects WHERE project_id=?",
                    (workspace.project_id,),
                ).fetchone()[0]
            self.assertEqual(after_text, saved_text)

    def test_multiple_units_round_trip_and_project_deletion_never_touches_records(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            paths = build_all_databases(directory)
            records = sqlite3.connect(paths["records"])
            try:
                records.execute(
                    "INSERT INTO accounting_records(record_id,status,created_at,standard_id,"
                    "standard_version,algorithm_version,input_snapshot_json,calculation_snapshot_json,"
                    "parameter_snapshot_json,warnings_json) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (
                        "record.immutable",
                        "COMPLETED",
                        "2026-09-23T00:00:00+00:00",
                        "gbt_32151_34_2024",
                        "2024",
                        "algorithm.1",
                        "{}",
                        "{}",
                        "[]",
                        "[]",
                    ),
                )
                records.execute(
                    "INSERT INTO audit_log(audit_id,record_id,action,occurred_at,actor,details_json) "
                    "VALUES(?,?,?,?,?,?)",
                    ("audit.immutable", "record.immutable", "CREATE", "2026-09-23T00:00:00+00:00", "test", "{}"),
                )
                records.commit()
            finally:
                records.close()

            service = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(paths["projects"]))
            initial = service.new_workspace("炭素材料企业 2025")
            whole_site = replace(
                initial.units[0],
                form_state={"enterprise_name": "炭素材料企业", "fuel_rows": [{"row_id": "fuel-row-1", "kind": "天然气"}]},
                result_snapshot={"total": "12.345", "unit": "tCO₂"},
                record_ids=("record.immutable",),
            )
            process = AccountingUnitWorkspace(
                unit_id="unit.graphitization",
                name="石墨化工序",
                unit_type=AccountingUnitType.PROCESS,
                position=1,
                form_state={"source_enabled": {"P03": True}, "graphitization": {"gc": "100"}},
                result_snapshot={"total": "8.000", "unit": "tCO₂"},
                record_ids=("record.process",),
                input_fingerprint="fingerprint.process",
            )
            workspace = replace(
                initial,
                active_unit_id=process.unit_id,
                units=(whole_site, process),
            )
            service.save(workspace)

            reloaded = service.get(workspace.project_id)
            self.assertEqual(reloaded, workspace)
            self.assertEqual(service.list_all(), (workspace,))
            self.assertTrue(service.delete(workspace.project_id))
            self.assertIsNone(service.get(workspace.project_id))

            records = sqlite3.connect(paths["records"])
            try:
                self.assertEqual(records.execute("SELECT COUNT(*) FROM accounting_records").fetchone()[0], 1)
                self.assertEqual(records.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0], 1)
            finally:
                records.close()

    def test_a_project_cannot_be_saved_without_a_unit_or_valid_active_unit(self) -> None:
        with self.assertRaises(ValueError):
            ProjectWorkspace("project.bad", "Bad", "missing", ())

    def test_project_migration_errors_fail_safely(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "projects.sqlite"
            SQLiteProjectWorkspaceRepository(database)
            connection = sqlite3.connect(database)
            try:
                connection.execute(
                    "INSERT INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                    (999, "future_migration", "2099-01-01T00:00:00+00:00"),
                )
                connection.commit()
            finally:
                connection.close()
            with self.assertRaises(MigrationError):
                SQLiteProjectWorkspaceRepository(database)

            unopenable = Path(directory) / "unopenable.sqlite"
            unopenable.mkdir()
            with self.assertRaises(MigrationError):
                SQLiteProjectWorkspaceRepository(unopenable)

    def test_corrupt_workspace_json_is_reported_without_partial_data(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "projects.sqlite"
            repository = SQLiteProjectWorkspaceRepository(database)
            workspace = ProjectWorkspaceService.new_workspace("损坏项目")
            repository.save(workspace)
            connection = sqlite3.connect(database)
            try:
                connection.execute(
                    "UPDATE accounting_units SET form_state_json=? WHERE unit_id=?",
                    ("{broken-json", workspace.active_unit_id),
                )
                connection.commit()
            finally:
                connection.close()

            with self.assertRaisesRegex(ProjectWorkspaceRepositoryError, "invalid project JSON"):
                repository.list_all()
            with self.assertRaisesRegex(ProjectWorkspaceRepositoryError, "invalid project JSON"):
                repository.get(workspace.project_id)

    def test_record_link_open_failure_reports_that_recovery_marker_was_not_saved(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repository = SQLiteProjectWorkspaceRepository(Path(directory) / "projects.sqlite")
            service = ProjectWorkspaceService(repository)
            initial = service.new_workspace()
            linked = service.with_record_link(
                initial, initial.active_unit_id, "record.kept",
                result_snapshot={"record_id": "record.kept"}, input_fingerprint="kept",
            )

            with patch("packages.persistence.projects_repository.sqlite3.connect",
                       side_effect=sqlite3.OperationalError("unable to open database file")):
                with self.assertRaises(ProjectRecordAssociationError) as failure:
                    repository.save_after_record(linked, "record.kept")

            self.assertFalse(failure.exception.recovery_pending)
            self.assertFalse(failure.exception.association_saved)

    def test_pending_record_link_recovers_after_project_save_failure(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "projects.sqlite"
            repository = SQLiteProjectWorkspaceRepository(database)
            initial = ProjectWorkspaceService.new_workspace("关联恢复项目")
            unit = replace(
                initial.units[0],
                form_state={"enterpriseNameInput": "恢复企业"},
                result_snapshot={"record_id": "record.recover", "total": "1"},
                record_ids=("record.recover",),
                input_fingerprint="fingerprint.recover",
            )
            workspace = replace(initial, units=(unit,))
            original_save = repository._save
            repository._save = lambda _workspace, **_options: (_ for _ in ()).throw(  # type: ignore[method-assign]
                ProjectWorkspaceRepositoryError("simulated project write failure")
            )
            with self.assertRaisesRegex(ProjectWorkspaceRepositoryError, "queued for recovery"):
                repository.save_after_record(workspace, "record.recover")
            repository._save = original_save  # type: ignore[method-assign]

            connection = sqlite3.connect(database)
            try:
                self.assertEqual(
                    connection.execute("SELECT record_id FROM pending_record_links").fetchall(),
                    [("record.recover",)],
                )
            finally:
                connection.close()

            recovered = SQLiteProjectWorkspaceRepository(database)
            self.assertEqual(recovered.get(workspace.project_id), workspace)
            connection = sqlite3.connect(database)
            try:
                self.assertEqual(
                    connection.execute("SELECT COUNT(*) FROM pending_record_links").fetchone()[0],
                    0,
                )
            finally:
                connection.close()

    def test_bad_pending_link_isolates_only_its_project_until_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "projects.sqlite"
            repository = SQLiteProjectWorkspaceRepository(database)
            service = ProjectWorkspaceService(repository)
            affected = service.save(service.new_workspace("待恢复项目"))
            available = service.save(service.new_workspace("其他项目"))

            def queue_link(project: ProjectWorkspace, record_id: str) -> ProjectWorkspace:
                linked = service.with_record_link(
                    project, project.active_unit_id, record_id,
                    result_snapshot={"record_id": record_id}, input_fingerprint="input",
                )
                with patch.object(repository, "_save", side_effect=ProjectWorkspaceRepositoryError("interrupted")):
                    with self.assertRaises(ProjectRecordAssociationError):
                        service.save_after_record(linked, record_id)
                return linked

            bad_id = "record.affected"
            queue_link(affected, bad_id)
            queue_link(available, "record.available")
            with closing(sqlite3.connect(database)) as connection, connection:
                original_payload = connection.execute(
                    "SELECT workspace_json FROM pending_record_links WHERE record_id=?", (bad_id,),
                ).fetchone()[0]
                connection.execute(
                    "UPDATE pending_record_links SET workspace_json=? WHERE record_id=?", ("{damaged", bad_id),
                )

            # An already-open repository also detects a newly damaged marker.
            with self.assertRaises(ProjectWorkspaceReadOnlyError):
                service.save(replace(affected, name="无法保存的改名"))

            reopened = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(database))
            self.assertEqual({project.project_id for project in reopened.list_all()}, {affected.project_id, available.project_id})
            self.assertEqual(reopened.get(affected.project_id), affected)
            issue = reopened.recovery_issue(affected.project_id)
            self.assertIsNotNone(issue)
            self.assertEqual((issue.project_id, issue.record_id, issue.unit_id),
                             (affected.project_id, bad_id, affected.active_unit_id))
            self.assertIsNone(reopened.recovery_issue(available.project_id))
            with self.assertRaises(ProjectWorkspaceReadOnlyError):
                reopened.assert_writable(affected.project_id)
            with self.assertRaises(ProjectWorkspaceReadOnlyError):
                reopened.delete(affected.project_id)
            attempted = service.with_record_link(
                affected, affected.active_unit_id, "record.new",
                result_snapshot={"record_id": "record.new"}, input_fingerprint="input",
            )
            with self.assertRaises(ProjectWorkspaceReadOnlyError):
                reopened.save_after_record(attempted, "record.new")
            recovered_available = reopened.get(available.project_id)
            self.assertEqual(recovered_available.units[0].record_ids, ("record.available",))
            reopened.save(replace(recovered_available, name="可保存的项目"))
            self.assertTrue(reopened.delete(available.project_id))

            with closing(sqlite3.connect(database)) as connection, connection:
                self.assertEqual(connection.execute(
                    "SELECT record_id,workspace_json FROM pending_record_links",
                ).fetchall(), [(bad_id, "{damaged")])
                connection.execute(
                    "UPDATE pending_record_links SET workspace_json=? WHERE record_id=?", (original_payload, bad_id),
                )

            restored = ProjectWorkspaceService(SQLiteProjectWorkspaceRepository(database))
            self.assertEqual(restored.recovery_issues(), ())
            restored.assert_writable(affected.project_id)
            saved = restored.get(affected.project_id)
            self.assertEqual(saved.units[0].record_ids, (bad_id,))
            self.assertEqual(restored.save(replace(saved, name="项目已恢复")).name, "项目已恢复")

    def test_pending_link_storage_failure_remains_a_repository_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "projects.sqlite"
            repository = SQLiteProjectWorkspaceRepository(database)
            with closing(sqlite3.connect(database)) as connection, connection:
                connection.execute("ALTER TABLE pending_record_links RENAME TO unavailable_links")

            with self.assertRaisesRegex(ProjectWorkspaceRepositoryError, "cannot inspect pending record links"):
                SQLiteProjectWorkspaceRepository(database)
            with self.assertRaisesRegex(ProjectWorkspaceRepositoryError, "cannot inspect pending record links"):
                repository.recovery_issues()

    def test_pending_marker_clear_failure_does_not_overwrite_newer_explicit_save(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "projects.sqlite"
            repository = SQLiteProjectWorkspaceRepository(database)
            initial = ProjectWorkspaceService.new_workspace("original")
            linked_unit = replace(
                initial.units[0],
                form_state={"enterprise_name": "original input"},
                result_snapshot={"record_id": "record.clear", "total": "1"},
                record_ids=("record.clear",),
                input_fingerprint="fingerprint.clear",
            )
            linked = replace(initial, units=(linked_unit,))
            original_clear = repository._clear_pending_link
            repository._clear_pending_link = lambda _record_id: (_ for _ in ()).throw(  # type: ignore[method-assign]
                ProjectWorkspaceRepositoryError("simulated marker clear failure")
            )
            with self.assertRaisesRegex(ProjectWorkspaceRepositoryError, "clear failure"):
                repository.save_after_record(linked, "record.clear")
            repository._clear_pending_link = original_clear  # type: ignore[method-assign]
            linked = repository.get(initial.project_id)
            assert linked is not None

            newer_unit = replace(
                linked_unit,
                form_state={"enterprise_name": "newer input"},
            )
            newer = replace(linked, name="newer explicit save", units=(newer_unit,))
            repository.save(newer)

            reopened = SQLiteProjectWorkspaceRepository(database)
            recovered = reopened.get(initial.project_id)
            self.assertIsNotNone(recovered)
            assert recovered is not None
            self.assertEqual(recovered.name, "newer explicit save")
            self.assertEqual(recovered.units[0].form_state, {"enterprise_name": "newer input"})
            self.assertEqual(recovered.units[0].record_ids, ("record.clear",))
            self.assertEqual(recovered.units[0].result_snapshot, linked_unit.result_snapshot)
            connection = sqlite3.connect(database)
            try:
                self.assertEqual(
                    connection.execute("SELECT COUNT(*) FROM pending_record_links").fetchone()[0],
                    0,
                )
            finally:
                connection.close()

    def test_pending_link_merges_into_newer_save_without_replacing_project_input(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "projects.sqlite"
            repository = SQLiteProjectWorkspaceRepository(database)
            initial = ProjectWorkspaceService.new_workspace("original")
            initial = repository.save(initial)
            pending_unit = replace(
                initial.units[0],
                form_state={"enterprise_name": "calculated input"},
                result_snapshot={"record_id": "record.merge", "total": "2"},
                record_ids=("record.merge",),
                input_fingerprint="fingerprint.merge",
            )
            pending = replace(initial, units=(pending_unit,))
            original_save = repository._save
            repository._save = lambda _workspace, **_options: (_ for _ in ()).throw(  # type: ignore[method-assign]
                ProjectWorkspaceRepositoryError("simulated project write failure")
            )
            with self.assertRaisesRegex(ProjectWorkspaceRepositoryError, "queued for recovery"):
                repository.save_after_record(pending, "record.merge")
            repository._save = original_save  # type: ignore[method-assign]

            newer_unit = replace(
                initial.units[0],
                form_state={"enterprise_name": "newer input"},
            )
            newer = replace(initial, name="newer explicit save", units=(newer_unit,))
            repository.save(newer)

            reopened = SQLiteProjectWorkspaceRepository(database)
            recovered = reopened.get(initial.project_id)
            self.assertIsNotNone(recovered)
            assert recovered is not None
            self.assertEqual(recovered.name, "newer explicit save")
            self.assertEqual(recovered.units[0].form_state, {"enterprise_name": "newer input"})
            self.assertEqual(recovered.units[0].record_ids, ("record.merge",))
            self.assertEqual(recovered.units[0].result_snapshot, pending_unit.result_snapshot)
            self.assertEqual(recovered.units[0].input_fingerprint, "fingerprint.merge")
            connection = sqlite3.connect(database)
            try:
                self.assertEqual(
                    connection.execute("SELECT COUNT(*) FROM pending_record_links").fetchone()[0],
                    0,
                )
            finally:
                connection.close()

    def test_pending_link_keeps_a_later_explicitly_saved_result(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "projects.sqlite"
            repository = SQLiteProjectWorkspaceRepository(database)
            initial = ProjectWorkspaceService.new_workspace("original")
            initial = repository.save(initial)
            pending_unit = replace(
                initial.units[0],
                result_snapshot={"record_id": "record.pending", "total": "2"},
                record_ids=("record.pending",),
                input_fingerprint="fingerprint.pending",
            )
            pending = replace(initial, units=(pending_unit,))
            original_save = repository._save
            repository._save = lambda _workspace, **_options: (_ for _ in ()).throw(  # type: ignore[method-assign]
                ProjectWorkspaceRepositoryError("simulated project write failure")
            )
            with self.assertRaisesRegex(ProjectWorkspaceRepositoryError, "queued for recovery"):
                repository.save_after_record(pending, "record.pending")
            repository._save = original_save  # type: ignore[method-assign]

            later_result = {"record_id": "record.later", "total": "3"}
            later_unit = replace(
                initial.units[0],
                form_state={"enterprise_name": "later input"},
                result_snapshot=later_result,
                record_ids=("record.later",),
                input_fingerprint="fingerprint.later",
            )
            repository.save(replace(initial, name="later project", units=(later_unit,)))

            reopened = SQLiteProjectWorkspaceRepository(database)
            recovered = reopened.get(initial.project_id)
            self.assertIsNotNone(recovered)
            assert recovered is not None
            self.assertEqual(recovered.name, "later project")
            self.assertEqual(recovered.units[0].form_state, {"enterprise_name": "later input"})
            self.assertEqual(
                recovered.units[0].record_ids,
                ("record.pending", "record.later"),
            )
            self.assertEqual(recovered.units[0].result_snapshot, later_result)
            self.assertEqual(recovered.units[0].input_fingerprint, "fingerprint.later")


if __name__ == "__main__":
    unittest.main()
