from __future__ import annotations

import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from apps.carbon_accounting_desktop.config import AppConfig
from apps.carbon_accounting_desktop.release_info import CORE_VERSION, RELEASE_VERSION
from scripts.build_environment import RUNTIME_DISTRIBUTIONS
from scripts.build_installer import (
    DOC_MANIFEST,
    INSTALLER_NAME,
    RELEASE_KIT_NAME,
    _sha256,
    build_installer,
    verify_installer_documents,
)
from scripts.release_documents import (
    DATA_PATH,
    GUIDE_NAME,
    LOG_PATH,
    PROJECT_ROOT,
    SUPPORT_NAME,
    repository_documents,
)


class ReleaseDocumentsTest(unittest.TestCase):
    def test_repository_blocks_and_support_rows(self) -> None:
        self.assertEqual(repository_documents(), ())
        support = (PROJECT_ROOT / "docs" / SUPPORT_NAME).read_text(encoding="utf-8")
        editions = re.findall(r"^\| (GB/T 3215[01](?:\.\d+)?—\d{4}) ", support, flags=re.M)
        self.assertEqual(len(editions), 53)
        self.assertEqual(len(set(editions)), len(editions))
        self.assertNotIn("STANDARD_ISSUES_REGISTER", support)
        self.assertNotIn("../specs", support)

    def test_support_tables_have_consistent_columns(self) -> None:
        support = (PROJECT_ROOT / "docs" / SUPPORT_NAME).read_text(encoding="utf-8")
        for table in re.findall(r"(?:^\|[^\n]+\n)+", support, flags=re.M):
            lines = table.splitlines()
            expected_separators = lines[0].count("|")
            for line in lines[1:]:
                self.assertEqual(line.count("|"), expected_separators, line)

    def test_shared_paths_match_desktop_defaults(self) -> None:
        with patch.dict(os.environ, LOCALAPPDATA=r"C:\release-test"):
            config = AppConfig()
            self.assertEqual(config.app_version, CORE_VERSION)
            self.assertEqual(
                str(config.resolved_records_database().parent),
                DATA_PATH.replace("%LOCALAPPDATA%", r"C:\release-test"),
            )
            self.assertEqual(
                str(config.resolved_log_directory()),
                LOG_PATH.replace("%LOCALAPPDATA%", r"C:\release-test"),
            )

    def _fixture(self, root: Path) -> tuple[Path, Path, dict]:
        artifact = root / "artifact"
        artifact.mkdir()
        app = artifact / "QingzhouCarbonAccounting.exe"
        app.write_bytes(b"test fixture")
        materials = root / "materials"
        licenses = materials / "docs/third-party"
        licenses.mkdir(parents=True)
        runtime_components = {name: "1" for name in RUNTIME_DISTRIBUTIONS}
        (materials / "docs/components.json").write_text(json.dumps([
            {"package": name, "version": version, "upstream": "https://example.com/" + name}
            for name, version in runtime_components.items()
        ]), encoding="utf-8")
        (materials / "ChineseSimplified.isl").write_text("Test fixture", encoding="utf-8")
        for name in (
            "GPL-3.0.txt", "LGPL-3.0.txt", "CPython-3.12.12-LICENSE.txt",
            "CPython-Windows-3.12.12-LICENSE.txt",
        ):
            (licenses / name).write_text("Test fixture", encoding="utf-8")
        manifest = {
            "source_commit": "a" * 40,
            "standard_profile": "full",
            "release_version": RELEASE_VERSION,
            "catalog_data_version": "test-version",
            "database_schema_versions": {"projects": "006"},
            "build_environment": {
                "Qt": "6.11.2", "PySide6": "6.11.2", "PyInstaller": "6.22.3",
                "Python": "3.12.12",
            },
            "runtime_components": runtime_components,
            "files": [{"path": app.name, "sha256": _sha256(app), "size": app.stat().st_size}],
        }
        (artifact / "build-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        return artifact, materials, manifest

    def test_stage_rejects_duplicate_and_changed_documents(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            artifact, materials, manifest = self._fixture(root)
            destination = root / "output"
            with patch("scripts.build_installer.inspect_release", return_value=()) as audit:
                build_installer(artifact, materials, destination)
            self.assertEqual(audit.call_count, 2)
            stage = destination / "build"
            docs = stage / "docs"
            guide = docs / GUIDE_NAME
            text = guide.read_text(encoding="utf-8-sig")
            self.assertIn(DATA_PATH, text)
            self.assertIn(INSTALLER_NAME, text)
            self.assertIn(SUPPORT_NAME, text)
            self.assertNotIn("685", text)
            self.assertNotIn("部分民航工况仍有解释项", text)
            self.assertIn(GUIDE_NAME, json.loads((docs / DOC_MANIFEST).read_text(encoding="utf-8"))["files"])
            (docs / "GHGTOOL-beta-guide-zh-CN.txt").write_bytes(guide.read_bytes())
            with self.assertRaisesRegex(ValueError, "文档清单不符"):
                verify_installer_documents(stage, manifest)
            (docs / "GHGTOOL-beta-guide-zh-CN.txt").unlink()
            guide.write_text("已修改", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "摘要清单不符"):
                verify_installer_documents(stage, manifest)

    def test_installer_and_kit_checksums_use_output_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            artifact, materials, _ = self._fixture(root)
            compiler = root / "ISCC.exe"
            compiler.touch()
            destination = root / "output"
            release = destination / "release"

            def write_compiled_installer(*args, **kwargs) -> None:
                (release / INSTALLER_NAME).write_bytes(b"mock Inno Setup output")

            with (
                patch("scripts.build_installer.inspect_release", return_value=()),
                patch("scripts.build_installer.subprocess.run", side_effect=write_compiled_installer),
            ):
                build_installer(artifact, materials, destination, compiler=compiler)

            kit = release / RELEASE_KIT_NAME
            sums = (release / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
            self.assertEqual(sums, [
                f"{_sha256(release / INSTALLER_NAME)}  {INSTALLER_NAME}",
                f"{_sha256(kit)}  {kit.name}",
            ])
            with ZipFile(kit) as archive:
                self.assertEqual(
                    archive.read("docs/" + GUIDE_NAME),
                    (destination / "build" / "docs" / GUIDE_NAME).read_bytes(),
                )
                self.assertNotIn("docs/GHGTOOL-beta-guide-zh-CN.txt", archive.namelist())

    def test_stage_rejects_materials_for_another_python(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            artifact, materials, _ = self._fixture(root)
            (materials / "docs/third-party/CPython-3.12.12-LICENSE.txt").unlink()
            with (
                patch("scripts.build_installer.inspect_release", return_value=()),
                self.assertRaisesRegex(ValueError, "CPython-3.12.12-LICENSE.txt"),
            ):
                build_installer(artifact, materials, root / "output")
            self.assertFalse((root / "output").exists())
