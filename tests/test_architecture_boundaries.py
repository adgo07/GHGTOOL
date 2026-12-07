from __future__ import annotations

import ast
import subprocess
import sys
import unittest
from pathlib import Path


PACKAGES_ROOT = Path(__file__).resolve().parents[1] / "packages"


def _module_name(path: Path) -> str:
    relative = path.relative_to(PACKAGES_ROOT.parent).with_suffix("")
    parts = relative.parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _resolve_import(path: Path, node: ast.Import | ast.ImportFrom) -> tuple[str, ...]:
    if isinstance(node, ast.Import):
        return tuple(alias.name for alias in node.names)

    if node.level == 0:
        return (node.module or "",)

    current = _module_name(path).split(".")
    if path.name != "__init__.py":
        current.pop()
    parent = current[: max(0, len(current) - node.level + 1)]
    if node.module:
        parent.extend(node.module.split("."))
    return (".".join(parent),)


def _python_files(root: Path) -> tuple[Path, ...]:
    return tuple(sorted(root.rglob("*.py")))


def _imports(path: Path) -> tuple[tuple[str, ast.AST], ...]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[tuple[str, ast.AST]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            found.extend((module, node) for module in _resolve_import(path, node))
    return tuple(found)


_LAYER_DEPENDENCIES = {
    "core": {"core"},
    "standards": {"core", "standards"},
    "application": {"application", "core", "standards", "excel_template_resources"},
    "excel": {"excel", "application", "core", "infrastructure", "standards", "user_copy", "excel_template_resources"},
    "infrastructure": {"infrastructure", "core", "user_copy"},
    "persistence": {"persistence", "core", "standards", "reference_data", "product_version"},
    "reference_data": {"reference_data", "core", "standards", "excel_template_resources"},
    "ui": {"ui", "application", "core", "user_copy", "qt_chinese_resource", "product_version"},
}

# Historical entry points for callers outside the current composition root.
_COMPATIBILITY_IMPORTS = {
    ('application/enterprise_workbook.py', 'packages.excel.enterprise_workbook'),
    ('application/industry_workbook.py', 'packages.excel.industry_workbook'),
    ('application/legacy_excel_factories.py', 'packages.excel.carbon_material_adapter'),
    ('application/legacy_excel_factories.py', 'packages.excel.enterprise_workbook'),
    ('core/parameter_resolution.py', 'packages.standards.g05_rule_catalog'),
    ('persistence/_legacy_factories.py', 'packages.application.catalog_queries'),
    ('persistence/_legacy_factories.py', 'packages.application.project_payload_codec'),
}

# Existing desktop file operations and default renderer wiring.
_UI_ADAPTER_IMPORTS = {
    ('ui/export_location.py', 'packages.infrastructure.export_files'),
    ('ui/industry_review.py', 'packages.excel.industry_workbook'),
    ('ui/report_export.py', 'packages.infrastructure.export_files'),
    ('ui/report_export.py', 'packages.infrastructure.reporting'),
}

# Types, errors, labels, and field metadata read by the desktop.
_UI_TYPE_AND_METADATA_IMPORTS = {
    ('ui/carbon_material_energy.py', 'packages.standards.carbon_material'),
    ('ui/carbon_material_excel.py', 'packages.standards.carbon_material'),
    ('ui/carbon_material_feedback.py', 'packages.standards.carbon_material'),
    ('ui/carbon_material_feedback.py', 'packages.standards.carbon_material_process_inputs'),
    ('ui/carbon_material_form_fields.py', 'packages.standards.carbon_material'),
    ('ui/carbon_material_fuel.py', 'packages.standards.carbon_material'),
    ('ui/carbon_material_fuel_controls.py', 'packages.standards.carbon_material'),
    ('ui/carbon_material_input.py', 'packages.standards.carbon_material'),
    ('ui/carbon_material_input.py', 'packages.standards.carbon_material_external_co2'),
    ('ui/carbon_material_input.py', 'packages.standards.carbon_material_input_policy'),
    ('ui/carbon_material_input.py', 'packages.standards.carbon_material_process_inputs'),
    ('ui/carbon_material_legacy_state.py', 'packages.standards.carbon_material'),
    ('ui/carbon_material_process_controls.py', 'packages.standards.carbon_material'),
    ('ui/carbon_material_process_controls.py', 'packages.standards.carbon_material_process_inputs'),
    ('ui/carbon_material_projects.py', 'packages.standards.carbon_material'),
    ('ui/carbon_material_row_widgets.py', 'packages.standards.carbon_material'),
    ('ui/carbon_material_row_widgets.py', 'packages.standards.carbon_material_input_policy'),
    ('ui/carbon_material_sections.py', 'packages.standards.carbon_material'),
    ('ui/carbon_material_state.py', 'packages.standards.carbon_material'),
    ('ui/carbon_material_state.py', 'packages.standards.carbon_material_input_policy'),
    ('ui/carbon_material_state.py', 'packages.standards.carbon_material_process_inputs'),
    ('ui/enterprise_page.py', 'packages.standards.industry_enterprise_rows'),
    ('ui/enterprise_page.py', 'packages.standards.industry_factor_policy'),
    ('ui/excel_import_page.py', 'packages.excel.ingress'),
    ('ui/factor_library_page.py', 'packages.standards.national_default_factors'),
    ('ui/record_experience.py', 'packages.standards.carbon_material'),
    ('ui/standard_library_page.py', 'packages.standards.catalog'),
}

# Current UI paths that invoke domain behavior, including mixed imports.
_UI_POLICY_IMPORTS = {
    ('ui/carbon_material_feedback.py', 'packages.standards.carbon_material_normalization'),
    ('ui/carbon_material_fuel.py', 'packages.standards.carbon_material_input_policy'),
    ('ui/carbon_material_fuel_controls.py', 'packages.standards.carbon_material_business_policy'),
    ('ui/carbon_material_fuel_controls.py', 'packages.standards.carbon_material_input_policy'),
    ('ui/carbon_material_input.py', 'packages.standards.carbon_material_normalization'),
    ('ui/carbon_material_page.py', 'packages.standards.carbon_material'),
    ('ui/carbon_material_process_controls.py', 'packages.standards.carbon_material_business_policy'),
    ('ui/carbon_material_process_controls.py', 'packages.standards.carbon_material_fume_segments'),
    ('ui/carbon_material_process_controls.py', 'packages.standards.carbon_material_input_policy'),
    ('ui/carbon_material_process_controls.py', 'packages.standards.carbon_material_normalization'),
    ('ui/enterprise_page.py', 'packages.standards.industry_enterprise_inputs'),
    ('ui/enterprise_page.py', 'packages.standards.industry_formula'),
}

_KNOWN_LAYER_IMPORTS = (
    _COMPATIBILITY_IMPORTS | _UI_ADAPTER_IMPORTS | _UI_TYPE_AND_METADATA_IMPORTS | _UI_POLICY_IMPORTS
)

_PLATFORM_OR_OFFICE_IMPORTS = {
    "_winapi", "msvcrt", "pythoncom", "pywintypes", "win32api",
    "win32com", "win32con", "win32file", "win32gui", "win32process",
    "winreg", "winsound", "openpyxl", "docx",
}


def _layer_imports(path: Path) -> tuple[tuple[str, int], ...]:
    imports = []
    for module, node in _imports(path):
        if isinstance(node, ast.ImportFrom) and (module == "packages" or not node.module):
            imports.extend((f"{module}.{alias.name}", node.lineno) for alias in node.names)
        else:
            imports.append((module, node.lineno))
    return tuple(imports)


def _violates_layer(layer: str, module: str) -> bool:
    root, _, local_name = module.partition(".")
    if root == "packages":
        return local_name.split(".", 1)[0] not in _LAYER_DEPENDENCIES[layer]
    if root.casefold() in {"pyside6", "tkinter", "ui"}:
        return layer != "ui"
    if root in {"sqlite3", "_sqlite3"}:
        return layer in {"ui", "core", "standards", "application"}
    return layer in {"core", "standards", "application"} and root in _PLATFORM_OR_OFFICE_IMPORTS


def _call_name(node: ast.Call) -> str | None:
    function = node.func
    if isinstance(function, ast.Name):
        return function.id
    if isinstance(function, ast.Attribute):
        return function.attr
    return None


class ArchitectureBoundaryTests(unittest.TestCase):
    def test_formal_carbon_record_does_not_read_knowledge_markdown(self) -> None:
        program = """
import os
from pathlib import Path
import sys
import unittest

knowledge = (Path.cwd() / 'knowledge').resolve()
reads = []
def observe(event, args):
    if event == 'open' and isinstance(args[0], (str, bytes)):
        path = Path(os.fsdecode(args[0]))
        if path.suffix.lower() == '.md' and path.resolve().is_relative_to(knowledge):
            reads.append(str(path))

sys.addaudithook(observe)
suite = unittest.defaultTestLoader.loadTestsFromName(
    'tests.test_numeric_contract_v1_adoption.NumericContractV1AdoptionTests.'
    'test_formal_result_and_record_algorithm_version_map_to_numeric_v1_profile'
)
assert unittest.TextTestRunner().run(suite).wasSuccessful()
assert not reads, reads
"""
        run = subprocess.run(
            [sys.executable, "-c", program], cwd=PACKAGES_ROOT.parent, capture_output=True, text=True
        )
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_neutral_offline_components_load_without_desktop_or_industry_packages(self) -> None:
        # -S runs without site-packages, including Qt, Office adapters and CoolProp.
        program = """
import sys
from packages.application.project_workspaces import ProjectWorkspaceService
from packages.application.standard_registry import StandardRegistry
from packages.standards.catalog import EmptyCatalogRepository

assert not any(name.startswith((
    'packages.standards.carbon_material', 'packages.excel', 'packages.infrastructure',
    'packages.ui', 'sqlite3', 'openpyxl', 'docx', 'PySide6',
)) for name in sys.modules)
"""
        run = subprocess.run(
            [sys.executable, "-S", "-c", program],
            cwd=PACKAGES_ROOT.parent,
            capture_output=True,
            text=True,
        )
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_layer_dependencies_follow_the_application_boundary(self) -> None:
        imports_outside_boundary: dict[tuple[str, str], list[int]] = {}
        for layer in _LAYER_DEPENDENCIES:
            root = PACKAGES_ROOT / layer
            self.assertTrue(root.is_dir(), f"Configured layer is missing: {root}")
            for path in _python_files(root):
                filename = path.relative_to(PACKAGES_ROOT).as_posix()
                for module, line in _layer_imports(path):
                    if _violates_layer(layer, module):
                        imports_outside_boundary.setdefault((filename, module), []).append(line)

        discovered = set(imports_outside_boundary)
        added = sorted(discovered - _KNOWN_LAYER_IMPORTS)
        stale = sorted(_KNOWN_LAYER_IMPORTS - discovered)
        details = [
            f"{filename}:{line}: prohibited import {module}"
            for filename, module in added
            for line in imports_outside_boundary[filename, module]
        ]
        details.extend(f"{filename}: remove unused exception for {module}" for filename, module in stale)
        self.assertSetEqual(discovered, _KNOWN_LAYER_IMPORTS, "\n".join(details))

    def test_ui_does_not_construct_sqlite_record_repository(self) -> None:
        violations: list[str] = []
        for path in _python_files(PACKAGES_ROOT / "ui"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            imported_names = {"SQLiteRecordRepository"}
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    imported_names.update(
                        alias.asname or alias.name
                        for alias in node.names
                        if alias.name == "SQLiteRecordRepository"
                    )
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and _call_name(node) in imported_names:
                    violations.append(f"{path.relative_to(PACKAGES_ROOT.parent)}:{node.lineno}")
        self.assertEqual(violations, [], "UI must receive its record repository from the composition root")

    def test_excel_adapters_do_not_import_record_write_ports(self) -> None:
        violations = []
        for path in _python_files(PACKAGES_ROOT / "excel"):
            for module, node in _imports(path):
                if module not in {"packages.core", "packages.core.repositories"}:
                    continue
                if isinstance(node, ast.ImportFrom):
                    for alias in node.names:
                        if alias.name in {"RecordRepository", "DetailedRecordRepository"}:
                            violations.append(f"{path.relative_to(PACKAGES_ROOT)}:{node.lineno}: {alias.name}")
        self.assertEqual(violations, [], "Excel preview must leave formal record creation to Application")

    def test_carbon_calculator_does_not_construct_or_persist_records(self) -> None:
        path = PACKAGES_ROOT / "standards" / "carbon_material.py"
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        violations: list[str] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            for module in _resolve_import(path, node):
                if module.startswith("packages.persistence"):
                    violations.append(f"{node.lineno}: imports {module}")
                if module == "packages.core.repositories":
                    prohibited_ports = {
                        "RecordRepository",
                        "DetailedRecordRepository",
                    }
                    for alias in node.names:
                        if alias.name in prohibited_ports:
                            violations.append(f"{node.lineno}: imports {alias.name}")
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = _call_name(node)
                if name in {"AccountingRecord", "InMemoryRecordRepository", "create", "create_with_details"}:
                    violations.append(f"{node.lineno}: calls {name}")
            if isinstance(node, ast.Name) and node.id == "record_repository":
                violations.append(f"{node.lineno}: references record_repository")
        self.assertEqual(violations, [], "calculator must stay pure; persistence belongs to Application")


if __name__ == "__main__":
    unittest.main()
