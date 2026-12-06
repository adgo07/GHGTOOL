from __future__ import annotations

from contextlib import closing, contextmanager
import os
from fnmatch import fnmatchcase
import json
from hashlib import sha256
from shutil import copytree
import sqlite3
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QLabel, QMessageBox

from apps.carbon_accounting_desktop.app import create_main_window
from apps.carbon_accounting_desktop.config import AppConfig
from apps.carbon_accounting_desktop.release_info import CORE_VERSION
from packages.application import ProjectWorkspaceService
from packages.persistence import (
    MigrationError,
    SQLiteProjectWorkspaceRepository,
    SQLiteRecordRepository,
    build_catalog_database,
    initialize_database,
)
from packages.persistence.sqlite import DATABASE_KINDS
from packages.reference_data import DEFAULT_SOURCE_PATH
from packages.ui.view_models import AppRoute
from scripts.build_standalone import (
    _remove_unpacked_docx_template,
    _remove_unused_virtual_keyboard,
    _remove_unused_pdf_image_plugin,
    _validate_approved_template_inputs,
    _publish_artifact,
    _write_manifest,
)
from scripts.inspect_release import (
    BUSINESS_RULES_PATH, STEAM_LICENSE_HASHES,
    V5_TEMPLATE_PATH,
    V6_TEMPLATE_PATH, V7_TEMPLATE_PATH, FGD_RUNTIME_RESOURCE,
    MATERIAL_RUNTIME_RESOURCE,
    V8_TEMPLATE_PATH, V9_TEMPLATE_PATH, V10_TEMPLATE_PATH, HEAT_RUNTIME_RESOURCE,
    V11_TEMPLATE_PATH, V11_TEMPLATE_SHA256,
    APPROVED_TEMPLATE_PATH,
    APPROVED_TEMPLATE_SHA256,
    COMPATIBILITY_TEMPLATE_PATH,
    COMPATIBILITY_TEMPLATE_SHA256,
    PRIOR_TEMPLATE_PATH,
    PREVIOUS_TEMPLATE_PATH,
    PREVIOUS_TEMPLATE_SHA256,
    REPORT_LAYOUT_PATH,
    ANNUAL_FACTOR_LIBRARY_PATH,
    NATIONAL_DEFAULT_FACTORS_PATH,
    inspect_release,
)
from scripts.verify_release_archive import verify_release_archive

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _copy_controlled_templates(root: Path) -> dict[Path, Path]:
    copied = {}
    copytree(PROJECT_ROOT / "migrations", root / "migrations", dirs_exist_ok=True,
             ignore=lambda _directory, names: {name for name in names if name.startswith(".")})
    from packages.ui.chinese import translation_path, TRANSLATION_RELATIVE
    target = root / TRANSLATION_RELATIVE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(translation_path().read_bytes())
    for relative in STEAM_LICENSE_HASHES:
        target=root/relative;target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes((PROJECT_ROOT/relative).read_bytes())
    runtime_rules = root / BUSINESS_RULES_PATH
    runtime_rules.parent.mkdir(parents=True, exist_ok=True)
    runtime_rules.write_bytes((PROJECT_ROOT / BUSINESS_RULES_PATH).read_bytes())
    material_rules = root / "resources" / MATERIAL_RUNTIME_RESOURCE
    material_rules.parent.mkdir(parents=True, exist_ok=True)
    material_rules.write_bytes((PROJECT_ROOT / "resources" / MATERIAL_RUNTIME_RESOURCE).read_bytes())
    fgd_rules = root / "resources" / FGD_RUNTIME_RESOURCE
    fgd_rules.write_bytes((PROJECT_ROOT / "resources" / FGD_RUNTIME_RESOURCE).read_bytes())
    heat_rules = root / "resources" / HEAT_RUNTIME_RESOURCE
    heat_rules.write_bytes((PROJECT_ROOT / "resources" / HEAT_RUNTIME_RESOURCE).read_bytes())
    for relative in (APPROVED_TEMPLATE_PATH, V11_TEMPLATE_PATH, V10_TEMPLATE_PATH, V9_TEMPLATE_PATH, V8_TEMPLATE_PATH, V7_TEMPLATE_PATH, V6_TEMPLATE_PATH, V5_TEMPLATE_PATH, PRIOR_TEMPLATE_PATH, PREVIOUS_TEMPLATE_PATH, COMPATIBILITY_TEMPLATE_PATH):
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((PROJECT_ROOT / relative).read_bytes())
        copied[relative] = target
    return copied


class G08DeliveryTests(unittest.TestCase):
    def test_windowed_diagnostic_exits_on_error_and_smoke_surfaces_the_cause(self):
        from scripts.smoke_standalone import _run_probe
        from scripts.standalone_entry import entry

        with tempfile.TemporaryDirectory() as directory:
            proof = Path(directory) / "chinese.json"
            with patch.object(sys, "argv", ["app.exe", "--probe-chinese", str(proof)]), \
                 patch.object(sys, "stderr", None), \
                 patch("scripts.standalone_entry.verify_chinese_resources", side_effect=RuntimeError("中文资源验证失败")):
                status = entry(built_standard_profile="building-gypsum")
            self.assertEqual(status, 1)
            self.assertFalse(proof.exists())
            result = subprocess.CompletedProcess([], status, stderr=b"")
            with patch("scripts.smoke_standalone.subprocess.run", return_value=result), \
                 self.assertRaisesRegex(RuntimeError, "中文资源验证失败"):
                _run_probe(Path("app.exe"), "--probe-chinese", proof, {}, timeout=30)

    def test_diagnostic_does_not_catch_desktop_startup_failure(self):
        from scripts.standalone_entry import entry

        with patch.object(sys, "argv", ["app.exe"]), \
             patch("scripts.standalone_entry.main", side_effect=RuntimeError("桌面启动失败")), \
             self.assertRaisesRegex(RuntimeError, "桌面启动失败"):
            entry()

    def test_unused_pdf_image_exclusion_preserves_png_svg_and_core(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            removed = ("PySide6/plugins/imageformats/qpdf.dll", "Qt6Pdf.dll", "PySide6/Qt6Pdf.dll")
            kept = ("PySide6/plugins/imageformats/qsvg.dll", "PySide6/plugins/imageformats/qjpeg.dll", "PySide6/Qt6Gui.dll")
            for relative in (*removed, *kept):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(relative.encode())
            _remove_unused_pdf_image_plugin(root)
            self.assertTrue(all(not (root / path).exists() for path in removed))
            for relative in kept:
                self.assertEqual((root / relative).read_bytes(), relative.encode())

    def test_pdf_image_exclusion_rejects_external_or_symlink_candidate(self):
        original_resolve, original_is_symlink = Path.resolve, Path.is_symlink
        for guard in ("symlink", "outside-root"):
            with self.subTest(guard=guard), tempfile.TemporaryDirectory() as directory:
                root = Path(directory) / "artifact"
                candidate = root / "PySide6/plugins/imageformats/qpdf.dll"
                candidate.parent.mkdir(parents=True)
                candidate.write_bytes(b"must-not-unlink")
                outside = Path(directory) / "external.dll"
                def resolve(path, *args, **kwargs):
                    return outside if guard == "outside-root" and path == candidate else original_resolve(path, *args, **kwargs)
                def is_symlink(path):
                    return (guard == "symlink" and path == candidate) or original_is_symlink(path)
                with patch.object(Path, "resolve", resolve), patch.object(Path, "is_symlink", is_symlink), patch.object(Path, "unlink") as unlink:
                    with self.assertRaisesRegex(RuntimeError, "external Qt component"):
                        _remove_unused_pdf_image_plugin(root)
                    unlink.assert_not_called()
                self.assertEqual(candidate.read_bytes(), b"must-not-unlink")

    def test_package_audit_rejects_unused_pdf_images_without_license_claim(self):
        for relative in ("Qt6Pdf.dll", "PySide6/Qt6Pdf.dll", "PySide6/plugins/imageformats/qpdf.dll"):
            with self.subTest(path=relative), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"unapproved package scope")
                issues = inspect_release(root)
                self.assertTrue(any("unused PDF image component" in issue for issue in issues))
                self.assertFalse(any("GPL-only Qt PDF" in issue for issue in issues))

    def test_actual_png_and_svg_resources_decode(self):
        from scripts.standalone_entry import verify_image_resources
        application = QApplication.instance() or QApplication([])
        result = verify_image_resources()
        self.assertEqual(set(result), {"branding/qingzhou_logo.png", "icons/home.svg"})
        self.assertTrue(all(min(size) > 0 for size in result.values()))

    def test_unused_virtual_keyboard_exclusion_keeps_native_qt_components(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            plugin=root/"PySide6/plugins/platforminputcontexts/qtvirtualkeyboardplugin.dll"
            plugin.parent.mkdir(parents=True)
            plugin.write_bytes(b"unused-plugin")
            (root/"Qt6VirtualKeyboard.dll").write_bytes(b"unused-module")
            nested_module=root/"PySide6/Qt6VirtualKeyboard.dll"
            nested_module.write_bytes(b"unused-module-qt612-layout")
            native_input=root/"PySide6/plugins/platforminputcontexts/nativeinput.dll"
            native_input.write_bytes(b"needed-native-input")
            nested_core=root/"PySide6/Qt6Core.dll"
            nested_core.write_bytes(b"needed-nested-native-library")
            (root/"Qt6Core.dll").write_bytes(b"needed-native-library")
            _remove_unused_virtual_keyboard(root)
            self.assertFalse(plugin.exists())
            self.assertFalse((root/"Qt6VirtualKeyboard.dll").exists())
            self.assertFalse(nested_module.exists())
            self.assertEqual(native_input.read_bytes(),b"needed-native-input")
            self.assertEqual(nested_core.read_bytes(),b"needed-nested-native-library")
            self.assertEqual((root/"Qt6Core.dll").read_bytes(),b"needed-native-library")

    def test_virtual_keyboard_exclusion_rejects_external_or_symlink_candidate(self):
        # Inject the two filesystem classifications without requiring Windows
        # symlink privileges or creating links outside the test directory.
        original_resolve = Path.resolve
        original_is_symlink = Path.is_symlink
        for guard in ("symlink", "outside-root"):
            with self.subTest(guard=guard), tempfile.TemporaryDirectory() as directory:
                root = Path(directory) / "artifact"
                candidate = root / "PySide6/Qt6VirtualKeyboard.dll"
                candidate.parent.mkdir(parents=True)
                candidate.write_bytes(b"must-not-unlink")
                outside = Path(directory) / "external.dll"
                def resolve(path, *args, **kwargs):
                    if guard == "outside-root" and path == candidate:
                        return outside
                    return original_resolve(path, *args, **kwargs)
                def is_symlink(path):
                    return (guard == "symlink" and path == candidate) or original_is_symlink(path)
                with patch.object(Path, "resolve", resolve), patch.object(Path, "is_symlink", is_symlink):
                    with patch.object(Path, "unlink") as unlink:
                        with self.assertRaisesRegex(RuntimeError, "external Qt component"):
                            _remove_unused_virtual_keyboard(root)
                        unlink.assert_not_called()
                self.assertEqual(candidate.read_bytes(), b"must-not-unlink")

    def test_package_audit_rejects_unapproved_copyleft_components(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/"Qt6VirtualKeyboard.dll").write_bytes(b"unexpected")
            self.assertTrue(any("GPL-only Qt Virtual Keyboard" in issue for issue in inspect_release(root)))


    def test_project_database_startup_failure_is_explained_to_user(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            logger = unittest.mock.Mock()
            with (
                patch.dict(os.environ, {"LOCALAPPDATA": directory}, clear=False),
                patch("apps.carbon_accounting_desktop.app.QApplication", return_value=QApplication.instance() or QApplication([])),
                patch("apps.carbon_accounting_desktop.app.configure_logging", return_value=logger),
                patch(
                    "apps.carbon_accounting_desktop.app.SQLiteProjectWorkspaceRepository",
                    side_effect=MigrationError("projects database is incompatible"),
                ),
                patch("apps.carbon_accounting_desktop.app.QMessageBox.critical") as critical,
            ):
                from apps.carbon_accounting_desktop.app import main

                self.assertEqual(main([]), 1)
            critical.assert_called_once()
            self.assertIn("核算记录数据库未被修改", critical.call_args.args[2])
            logger.close.assert_called_once()

    def test_final_version_and_catalog_manifest(self) -> None:
        with (PROJECT_ROOT / "pyproject.toml").open("rb") as stream:
            project = tomllib.load(stream)
        catalog = json.loads(
            (PROJECT_ROOT / "data-source" / "carbon_accounting" / "catalog.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(project["project"]["dynamic"], ["version"])
        self.assertEqual(
            project["tool"]["setuptools"]["dynamic"]["version"]["attr"],
            "packages.product_version.CORE_VERSION",
        )
        self.assertEqual(AppConfig().app_version, CORE_VERSION)
        self.assertEqual(catalog["manifest"]["schema_version"], "1.1.0")
        self.assertEqual(catalog["manifest"]["data_version"], "2026.11.25-series.1")
        self.assertEqual(catalog["manifest"]["app_compatibility"], "1.x")

    def test_frozen_runtime_resolves_bundled_catalog(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            bundle = Path(directory)
            bundled_catalog = bundle / "databases" / "catalog.sqlite"
            bundled_catalog.parent.mkdir(parents=True)
            bundled_catalog.touch()
            with patch.object(sys, "frozen", True, create=True), patch.object(
                sys, "_MEIPASS", str(bundle), create=True
            ):
                self.assertEqual(AppConfig().resolved_catalog_database(), bundled_catalog)

    def test_unknown_future_migration_version_is_safe_failure(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "user.sqlite"
            initialize_database(database, "user")
            connection = sqlite3.connect(database)
            try:
                connection.execute(
                    "INSERT INTO schema_migrations(version, name, applied_at) "
                    "VALUES (?, ?, ?)",
                    (999, "future_migration", "2099-01-01T00:00:00+00:00"),
                )
                connection.commit()
            finally:
                connection.close()
            with self.assertRaises(MigrationError):
                initialize_database(database, "user")

    def test_repeated_initialization_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "records.sqlite"
            initialize_database(database, "records")
            initialize_database(database, "records")
            connection = sqlite3.connect(database)
            try:
                self.assertEqual(
                    connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0],
                    4,
                )
                self.assertEqual(
                    dict(connection.execute("SELECT key, value FROM database_metadata"))["app_version"],
                    "1.1.0",
                )
            finally:
                connection.close()

    def test_unopenable_database_fails_as_migration_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database_directory = Path(directory) / "records.sqlite"
            database_directory.mkdir()
            with self.assertRaises(MigrationError):
                initialize_database(database_directory, "records")

    def test_release_audit_rejects_user_and_source_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory)
            (artifact / "QingzhouCarbonAccounting.exe").touch()
            (artifact / "records.sqlite").touch()
            (artifact / "source.pdf").touch()
            (artifact / "user-report.docx").touch()
            runtime_template = artifact / "docx" / "templates" / "default.docx"
            runtime_template.parent.mkdir(parents=True)
            runtime_template.touch()
            issues = inspect_release(artifact)
            self.assertTrue(any("unexpected database file" in issue for issue in issues))
            forbidden_documents = [
                issue for issue in issues if "forbidden source/document/secret file" in issue
            ]
            self.assertTrue(any("source.pdf" in issue for issue in forbidden_documents))
            self.assertTrue(any("user-report.docx" in issue for issue in forbidden_documents))
            self.assertFalse(any("docx/templates/default.docx" in issue for issue in forbidden_documents))

    def test_build_accepts_only_the_exact_approved_previous_and_compatibility_templates(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)
            templates = _copy_controlled_templates(source)
            template = templates[APPROVED_TEMPLATE_PATH]
            previous = templates[PREVIOUS_TEMPLATE_PATH]
            compatibility = templates[COMPATIBILITY_TEMPLATE_PATH]
            _validate_approved_template_inputs(source)
            self.assertEqual(sha256(template.read_bytes()).hexdigest(), APPROVED_TEMPLATE_SHA256)
            self.assertEqual(sha256(previous.read_bytes()).hexdigest(), PREVIOUS_TEMPLATE_SHA256)
            self.assertEqual(sha256(compatibility.read_bytes()).hexdigest(), COMPATIBILITY_TEMPLATE_SHA256)
            (template.parent / "user-template.xlsx").write_bytes(b"user content")
            with self.assertRaisesRegex(RuntimeError, "only the approved current, previous, and compatibility templates"):
                _validate_approved_template_inputs(source)
            (template.parent / "user-template.xlsx").unlink()
            (template.parent / "user-template.xlsm").write_bytes(b"user macro workbook")
            with self.assertRaisesRegex(RuntimeError, "only the approved current, previous, and compatibility templates"):
                _validate_approved_template_inputs(source)
            (template.parent / "user-template.xlsm").unlink()
            template.write_bytes(b"tampered approved template")
            with self.assertRaisesRegex(RuntimeError, "unexpected hash"):
                _validate_approved_template_inputs(source)
            template.write_bytes((PROJECT_ROOT / APPROVED_TEMPLATE_PATH).read_bytes())
            compatibility.write_bytes(b"tampered compatibility template")
            with self.assertRaisesRegex(RuntimeError, "unexpected hash"):
                _validate_approved_template_inputs(source)

    def test_office_documents_and_unapproved_resources_are_not_packaged(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)
            _copy_controlled_templates(source)
            for filename in ("user.docm", "user.odt", "user.ods", "user.bin"):
                with self.subTest(filename=filename):
                    unexpected = source / "resources" / filename
                    unexpected.write_bytes(b"user data")
                    with self.assertRaises(RuntimeError):
                        _validate_approved_template_inputs(source)
                    self.assertIn(f"unexpected resource file: resources/{filename}", inspect_release(source))
                    unexpected.unlink()

    def test_release_audit_rejects_template_hash_and_path_drift(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory)
            (artifact / "QingzhouCarbonAccounting.exe").write_bytes(b"standalone-stub")
            build_catalog_database(DEFAULT_SOURCE_PATH, artifact / "databases" / "catalog.sqlite")
            templates = _copy_controlled_templates(artifact)
            template = templates[APPROVED_TEMPLATE_PATH]
            template.write_bytes(b"tampered approved template")
            issues = inspect_release(artifact)
            self.assertIn(
                f"approved Excel template hash mismatch: {APPROVED_TEMPLATE_PATH.as_posix()}",
                issues,
            )
            unexpected = artifact / "resources" / "user-template.xlsx"
            unexpected.write_bytes(b"user workbook")
            issues = inspect_release(artifact)
            self.assertIn(
                "unexpected Excel workbook file: resources/user-template.xlsx",
                issues,
            )
            macro_workbook = artifact / "resources" / "user-template.xlsm"
            macro_workbook.write_bytes(b"user macro workbook")
            issues = inspect_release(artifact)
            self.assertIn(
                "unexpected Excel workbook file: resources/user-template.xlsm",
                issues,
            )

    def test_release_artifact_keeps_rpt02_layout_with_exact_exb01_template(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory)
            (artifact / "QingzhouCarbonAccounting.exe").write_bytes(b"standalone-stub")
            build_catalog_database(
                DEFAULT_SOURCE_PATH,
                artifact / "databases" / "catalog.sqlite",
            )
            templates = _copy_controlled_templates(artifact)
            template = templates[APPROVED_TEMPLATE_PATH]
            layout_path = artifact / REPORT_LAYOUT_PATH
            layout_path.parent.mkdir(parents=True)
            source_layout_path = PROJECT_ROOT / REPORT_LAYOUT_PATH
            layout_path.write_bytes(source_layout_path.read_bytes())
            national_factors = artifact / NATIONAL_DEFAULT_FACTORS_PATH
            national_factors.parent.mkdir(parents=True)
            national_factors.write_bytes((PROJECT_ROOT / NATIONAL_DEFAULT_FACTORS_PATH).read_bytes())
            annual_library = artifact / ANNUAL_FACTOR_LIBRARY_PATH
            annual_library.write_bytes((PROJECT_ROOT / ANNUAL_FACTOR_LIBRARY_PATH).read_bytes())

            with (PROJECT_ROOT / "pyproject.toml").open("rb") as stream:
                package_data = tomllib.load(stream)["tool"]["setuptools"]["package-data"]
            self.assertIn("*.json", package_data["packages.application.reporting"])
            self.assertIn(NATIONAL_DEFAULT_FACTORS_PATH.name, package_data["packages.standards"])
            self.assertIn(ANNUAL_FACTOR_LIBRARY_PATH.name, package_data["packages.standards"])
            actual_templates = tuple((PROJECT_ROOT / "resources/excel_templates").glob("*.xlsx"))
            self.assertTrue(actual_templates)
            for actual in actual_templates:
                resource = actual.relative_to(PROJECT_ROOT / "resources").as_posix()
                self.assertTrue(any(fnmatchcase(resource, pattern) for pattern in package_data["resources"]), resource)

            layout = json.loads(layout_path.read_text(encoding="utf-8"))
            source_layout = json.loads(source_layout_path.read_text(encoding="utf-8"))
            self.assertEqual(layout, source_layout)
            self.assertEqual(layout["version"], "3.0.6")
            self.assertEqual(layout["input_template_version"], "2.9.0")
            self.assertEqual(layout["input_template_sha256"], V11_TEMPLATE_SHA256)
            from packages.excel.templates import ExcelTemplateService
            current_template = ExcelTemplateService.default().get()
            self.assertEqual(current_template.template_version, "2.10.0")
            self.assertEqual(current_template.sha256, APPROVED_TEMPLATE_SHA256)
            self.assertEqual(
                layout["approved_sha256"],
                "c805e446994e0863221063109f2b425a545d0c7db88544ba5583102219c1d9e4",
            )
            self.assertEqual(
                layout["formula_free_sha256"],
                "78042e02b57701cfcb3b4a3fb86dbb6ec8e4fa66ec74cfed768433153d5fdc7e",
            )
            self.assertEqual(set(layout["tables"]), {f"b{index}" for index in range(1, 10)})
            self.assertEqual(
                sha256(template.read_bytes()).hexdigest(),
                APPROVED_TEMPLATE_SHA256,
            )

            _write_manifest(
                artifact,
                app_version="1.1.0",
                catalog_meta={
                    "schema_version": "1.1.0",
                    "data_version": "2026.11.25-series.1",
                },
            )
            manifest = json.loads((artifact / "build-manifest.json").read_text(encoding="utf-8"))
            manifest_paths = {entry["path"] for entry in manifest["files"]}
            self.assertIn(REPORT_LAYOUT_PATH.as_posix(), manifest_paths)
            self.assertIn(NATIONAL_DEFAULT_FACTORS_PATH.as_posix(), manifest_paths)
            self.assertIn(ANNUAL_FACTOR_LIBRARY_PATH.as_posix(), manifest_paths)
            self.assertIn(APPROVED_TEMPLATE_PATH.as_posix(), manifest_paths)
            self.assertIn(PREVIOUS_TEMPLATE_PATH.as_posix(), manifest_paths)
            self.assertIn(COMPATIBILITY_TEMPLATE_PATH.as_posix(), manifest_paths)
            self.assertEqual(
                sha256(templates[PREVIOUS_TEMPLATE_PATH].read_bytes()).hexdigest(),
                PREVIOUS_TEMPLATE_SHA256,
            )
            self.assertEqual(
                sha256(templates[COMPATIBILITY_TEMPLATE_PATH].read_bytes()).hexdigest(),
                COMPATIBILITY_TEMPLATE_SHA256,
            )
            self.assertEqual(inspect_release(artifact), ())
            manifest_path = artifact / "build-manifest.json"
            manifest_path.write_text(json.dumps(dict(manifest, catalog_data_version="stale")), encoding="utf-8")
            self.assertIn("manifest catalog_data_version differs from canonical source", inspect_release(artifact))
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            national_content = national_factors.read_bytes()
            national_factors.write_bytes(b"{}")
            self.assertIn("missing or inconsistent verified national emission factor data", inspect_release(artifact))
            national_factors.write_bytes(national_content)
            annual_library.write_bytes(b"{}")
            self.assertIn("missing or inconsistent annual factor applicability index", inspect_release(artifact))
            annual_library.write_bytes((PROJECT_ROOT / ANNUAL_FACTOR_LIBRARY_PATH).read_bytes())
            self.assertFalse((artifact / "docs").exists())

            original_workbook = artifact / "docs" / layout["approved_template"]
            original_workbook.parent.mkdir(parents=True)
            original_workbook.write_bytes(b"RPT02 original approved workbook")
            sample_report = artifact / "docs" / "rpt02" / "samples" / "sample.docx"
            sample_report.parent.mkdir(parents=True)
            sample_report.write_bytes(b"RPT02 acceptance sample")
            _write_manifest(
                artifact,
                app_version="1.1.0",
                catalog_meta={
                    "schema_version": "1.1.0",
                    "data_version": "2026.11.25-series.1",
                },
            )
            issues = inspect_release(artifact)
            self.assertIn(
                f"unexpected Excel workbook file: docs/{layout['approved_template']}",
                issues,
            )
            self.assertIn(
                "forbidden source/document/secret file: docs/rpt02/samples/sample.docx",
                issues,
            )

    def test_failed_package_publication_restores_previous_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            active = root / "release"
            active.mkdir()
            (active / "previous.exe").touch()
            staging = root / "staging"
            staging.mkdir()
            with self.assertRaises(FileNotFoundError):
                _publish_artifact(staging / "missing", active, clean=True)
            self.assertTrue((active / "previous.exe").is_file())
            candidate = staging / "package"
            candidate.mkdir()
            (candidate / "new.exe").touch()
            _publish_artifact(candidate, active, clean=True)
            self.assertTrue((active / "new.exe").is_file())
            self.assertFalse((active / "previous.exe").exists())

    def test_invalid_manifest_shape_and_duplicate_entries_report_findings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "build-manifest.json"
            for content, issue in (
                (None, "release manifest must be an object"),
                ({"files": None}, "manifest files must be a list"),
                ({"files": [{"path": "x"}, {"path": "x"}]}, "duplicate manifest file: x"),
            ):
                with self.subTest(issue=issue):
                    manifest.write_text(json.dumps(content), encoding="utf-8")
                    self.assertIn(issue, inspect_release(root))

    def test_uploaded_archive_preserves_manifest_file_set(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory)
            (artifact / "QingzhouCarbonAccounting.exe").write_bytes(b"standalone-stub")
            catalog_path = artifact / "databases" / "catalog.sqlite"
            build_catalog_database(DEFAULT_SOURCE_PATH, catalog_path, app_version="1.1.0")
            (artifact / "migrations").mkdir()
            (artifact / "migrations" / ".gitkeep").write_text("", encoding="utf-8")
            (artifact / "resources" / "icons").mkdir(parents=True)
            (artifact / "resources" / "icons" / ".gitkeep").write_text("", encoding="utf-8")
            templates = _copy_controlled_templates(artifact)
            approved_template = templates[APPROVED_TEMPLATE_PATH]
            reporting_layout = artifact / REPORT_LAYOUT_PATH
            reporting_layout.parent.mkdir(parents=True, exist_ok=True)
            reporting_layout.write_bytes((PROJECT_ROOT / REPORT_LAYOUT_PATH).read_bytes())
            national_factors = artifact / NATIONAL_DEFAULT_FACTORS_PATH
            national_factors.parent.mkdir(parents=True, exist_ok=True)
            national_factors.write_bytes((PROJECT_ROOT / NATIONAL_DEFAULT_FACTORS_PATH).read_bytes())
            (artifact / ANNUAL_FACTOR_LIBRARY_PATH).write_bytes((PROJECT_ROOT / ANNUAL_FACTOR_LIBRARY_PATH).read_bytes())
            templates = artifact / "docx" / "templates"
            templates.mkdir(parents=True)
            (templates / "default.docx").write_bytes(b"runtime-template")
            unpacked_template = templates / "default-docx-template" / "_rels"
            unpacked_template.mkdir(parents=True)
            (unpacked_template / ".rels").write_text("redundant", encoding="utf-8")
            _remove_unpacked_docx_template(artifact)
            self.assertFalse((templates / "default-docx-template").exists())
            self.assertTrue((templates / "default.docx").is_file())
            with patch("scripts.build_standalone._source_commit", return_value="checkout-sha"), patch.dict(os.environ, {"QZ_PR_HEAD_SHA": "pr-head-sha", "QZ_TESTED_MERGE_SHA": "tested-merge-sha"}, clear=False):
                _write_manifest(
                    artifact,
                    app_version="1.1.0",
                    catalog_meta={
                        "schema_version": "1.1.0",
                        "data_version": "2026.11.25-series.1",
                    },
                )
            manifest = json.loads((artifact / "build-manifest.json").read_text(encoding="utf-8"))
            manifest_paths = {entry["path"] for entry in manifest["files"]}
            self.assertNotIn("migrations/.gitkeep", manifest_paths)
            self.assertNotIn("resources/icons/.gitkeep", manifest_paths)
            self.assertIn(APPROVED_TEMPLATE_PATH.as_posix(), manifest_paths)
            self.assertIn(PREVIOUS_TEMPLATE_PATH.as_posix(), manifest_paths)
            self.assertIn(COMPATIBILITY_TEMPLATE_PATH.as_posix(), manifest_paths)
            self.assertIn(REPORT_LAYOUT_PATH.as_posix(), manifest_paths)
            self.assertIn(NATIONAL_DEFAULT_FACTORS_PATH.as_posix(), manifest_paths)
            self.assertIn(ANNUAL_FACTOR_LIBRARY_PATH.as_posix(), manifest_paths)
            compatibility_entry = next(
                entry for entry in manifest["files"]
                if entry["path"] == COMPATIBILITY_TEMPLATE_PATH.as_posix()
            )
            self.assertEqual(compatibility_entry["sha256"], COMPATIBILITY_TEMPLATE_SHA256)
            template_entry = next(
                entry for entry in manifest["files"]
                if entry["path"] == APPROVED_TEMPLATE_PATH.as_posix()
            )
            self.assertEqual(template_entry["sha256"], APPROVED_TEMPLATE_SHA256)
            previous_entry = next(
                entry for entry in manifest["files"]
                if entry["path"] == PREVIOUS_TEMPLATE_PATH.as_posix()
            )
            self.assertEqual(previous_entry["sha256"], PREVIOUS_TEMPLATE_SHA256)
            self.assertEqual(manifest["source_commit"], "checkout-sha")
            self.assertEqual(manifest["pr_head_sha"], "pr-head-sha")
            self.assertEqual(manifest["tested_merge_sha"], "tested-merge-sha")
            self.assertEqual(set(manifest["database_schema_versions"]), DATABASE_KINDS)
            with tempfile.TemporaryDirectory() as work_directory:
                for kind in sorted(DATABASE_KINDS):
                    database = catalog_path if kind == "catalog" else initialize_database(
                        Path(work_directory) / f"{kind}.sqlite", kind,
                    )
                    with closing(sqlite3.connect(database)) as connection:
                        actual_version = connection.execute(
                            "SELECT value FROM database_metadata WHERE key='schema_version'"
                        ).fetchone()[0]
                    self.assertEqual(manifest["database_schema_versions"][kind], actual_version)
            self.assertEqual(manifest["database_schema_versions"]["projects"], "006")
            self.assertGreater(verify_release_archive(artifact), 0)
            # Archive excludes repository placeholders; audit the same file set.
            (artifact / "migrations" / ".gitkeep").unlink()
            (artifact / "resources" / "icons" / ".gitkeep").unlink()
            # Exercise the documented CLI, not just imports under unittest's path.
            environment = os.environ.copy()
            environment.pop("PYTHONPATH", None)
            environment.pop("PYTHONHOME", None)
            with tempfile.TemporaryDirectory() as unrelated_cwd:
                command = [sys.executable, "-I", str(PROJECT_ROOT / "scripts/inspect_release.py"), str(artifact)]
                result = subprocess.run(command, cwd=unrelated_cwd, env=environment,
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("release-audit: PASS", result.stdout)
                # Invalid input must still fail by audit, not a Python import error.
                result = subprocess.run(command[:-1] + [unrelated_cwd], cwd=unrelated_cwd,
                                        env=environment, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("FAIL:", result.stdout)
                self.assertNotIn("Traceback", result.stderr)
            environment = manifest.pop("build_environment")
            (artifact / "build-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            self.assertIn("manifest missing build_environment", inspect_release(artifact))
            manifest["build_environment"] = {**environment, "Qt": "6.12.0"}
            (artifact / "build-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            self.assertTrue(any("build_environment Qt" in issue for issue in inspect_release(artifact)))
            manifest["build_environment"] = environment
            for kind in sorted(DATABASE_KINDS):
                with self.subTest(kind=kind):
                    original = manifest["database_schema_versions"][kind]
                    manifest["database_schema_versions"][kind] = "003" if kind == "projects" else "000"
                    (artifact / "build-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
                    self.assertIn(
                        f"manifest {kind} database schema version does not match release migrations",
                        inspect_release(artifact),
                    )
                    manifest["database_schema_versions"][kind] = original

            (artifact / "build-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with closing(sqlite3.connect(catalog_path)) as connection, connection:
                connection.execute("DELETE FROM schema_migrations WHERE version = 2")
            self.assertIn("catalog database migration history does not match release migrations", inspect_release(artifact))
            project_migration = artifact / "migrations/projects/006_legacy_industry_project_identity.sql"
            project_migration.write_text("SELECT 1;", encoding="utf-8")
            self.assertIn("packaged projects SQL migrations do not match the release source", inspect_release(artifact))

    def test_fresh_user_gui_calculate_and_reload_record_end_to_end(self) -> None:
        application = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog_path = build_catalog_database(DEFAULT_SOURCE_PATH, root / "catalog.sqlite")
            local_app_data = root / "localappdata"
            with patch.dict(os.environ, {"LOCALAPPDATA": str(local_app_data)}, clear=False):
                config = AppConfig(
                    catalog_database=catalog_path,
                    log_directory=root / "logs",
                )
                self.assertFalse(config.resolved_records_database().exists())
                self.assertFalse(config.resolved_projects_database().exists())
                first_project_service = ProjectWorkspaceService(
                    SQLiteProjectWorkspaceRepository(config.resolved_projects_database())
                )
                first_window = create_main_window(config, project_service=first_project_service)
                first_window.show()
                application.processEvents()
                first_shell = first_window.centralWidget()
                first_shell.navigate(AppRoute.NEW_ACCOUNTING)
                page = first_shell.pages[AppRoute.NEW_ACCOUNTING]
                page.enterprise_name.setText("G08 集成企业")
                page.boundary_confirmed.setChecked(True)
                page.calculate_button.click()
                application.processEvents()
                repository = SQLiteRecordRepository(config.resolved_records_database())
                records = repository.list_all()
                self.assertEqual(len(records), 1)
                self.assertEqual(records[0].input_snapshot.enterprise_name, "G08 集成企业")
                self.assertIn("tCO₂", page.result_total.text())
                self.assertTrue(config.resolved_projects_database().is_file())
                with patch(
                    "packages.ui.carbon_material_page.QMessageBox.question",
                    return_value=QMessageBox.StandardButton.Discard,
                ):
                    first_window.close()
                first_window.deleteLater()
                application.processEvents()

                second_project_service = ProjectWorkspaceService(
                    SQLiteProjectWorkspaceRepository(config.resolved_projects_database())
                )
                second_window = create_main_window(config, project_service=second_project_service)
                second_window.show()
                application.processEvents()
                second_shell = second_window.centralWidget()
                records_page = second_shell.pages[AppRoute.RECORDS]
                self.assertEqual(records_page.record_list.rowCount(), 1)
                records_page.record_list.cellWidget(0, 6).click()
                self.assertFalse(records_page.input_basis_view.audit_toggle.isChecked())
                self.assertEqual(records_page.input_basis_view.audit_toggle.accessibleName(), "展开来源与依据")
                detail = "\n".join(label.text() for label in records_page.input_basis_view.findChildren(QLabel)
                                   if label.objectName() == "recordBusinessBasisText")
                self.assertIn("G08 集成企业", detail)
                self.assertIn("标准版本：2024", detail)
                second_window.close()
                second_window.deleteLater()
                application.processEvents()
    def test_delivery_workflow_and_docs_exist(self) -> None:
        workflow = (PROJECT_ROOT / ".github" / "workflows" / "windows-ci.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("scripts/build_standalone.py", workflow)
        self.assertIn("scripts/inspect_release.py", workflow)
        self.assertIn("scripts/smoke_standalone.py", workflow)
        self.assertIn("scripts/verify_release_archive.py", workflow)
        self.assertIn("windows-python-312-merge-integration", workflow)
        self.assertIn("QZ_PR_HEAD_SHA", workflow)
        self.assertIn("include-hidden-files: false", workflow)
        self.assertTrue((PROJECT_ROOT / "docs" / "DELIVERY.md").is_file())
        self.assertIn("DELIVERY.md", (PROJECT_ROOT / "README.md").read_text(encoding="utf-8"))

    def test_actual_wheel_sdist_and_installed_templates_keep_every_current_resource(self):
        import scripts.verify_distribution_templates as verifier
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            ambient=root/"ambient";ambient.mkdir()
            # 模拟editable/site启动已导入源码resources；安装探针必须独立加载wheel。
            (ambient/"sitecustomize.py").write_text("import resources\n",encoding="utf-8")
            original_temp=verifier.tempfile.TemporaryDirectory
            @contextmanager
            def aliased_temp(*args,**kwargs):
                with original_temp(*args,**kwargs) as value:
                    runtime=Path(value)
                    # 有效但非规范路径，模拟Windows短路径/别名的词法差异。
                    yield str(runtime/".."/runtime.name)
            polluted_path=os.pathsep.join(filter(None,(str(ambient),str(PROJECT_ROOT),os.environ.get("PYTHONPATH",""))))
            with patch.dict(os.environ,{"PYTHONPATH":polluted_path}), \
                 patch.object(verifier.tempfile,"TemporaryDirectory",aliased_temp):
                result=verifier.verify_distribution_templates(PROJECT_ROOT,root/"distribution")
            actual={(path.relative_to(PROJECT_ROOT)).as_posix() for path in (PROJECT_ROOT/"resources/excel_templates").glob("*.xlsx")}
            self.assertEqual(set(result["templates"]),actual)
            self.assertTrue(result["wheel_sdist_and_installed_resources_match"])


if __name__ == "__main__":
    unittest.main()
