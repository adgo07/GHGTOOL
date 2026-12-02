from __future__ import annotations

import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class G00LayoutTest(unittest.TestCase):
    def test_required_skeleton_directories_exist(self) -> None:
        required_directories = (
            "apps/carbon_accounting_desktop",
            "packages/core",
            "packages/ui",
            "packages/standards",
            "packages/reference_data",
            "packages/persistence",
            "packages/audit",
            "specs/common",
            "specs/carbon_accounting",
            "data-source/common",
            "data-source/carbon_accounting",
            "resources/branding",
            "resources/icons",
            "migrations",
            "scripts",
            "build",
            "docs",
            "tests",
        )
        for relative_path in required_directories:
            self.assertTrue((PROJECT_ROOT / relative_path).is_dir(), relative_path)


if __name__ == "__main__":
    unittest.main()

