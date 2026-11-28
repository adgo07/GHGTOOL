"""P04A填写值来源回归：数值相等不授予C.1燃料参考身份。"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from PySide6.QtWidgets import QApplication
from packages.application.carbon_accounting import CarbonAccountingUseCase
from packages.persistence import SQLiteCatalogRepository
from packages.standards.carbon_material import ParameterSourceKind
from tests import test_b_fume_chain as fixtures


class FumeInputSourceTests(unittest.TestCase):
    fresh_page = fixtures.FumeQtExcelTests.fresh_page

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_gui_excel_filled_fch_and_c1_equal_number_remain_user_provided(self):
        with tempfile.TemporaryDirectory() as directory, self.fresh_page(
            Path(directory)
        ) as (gui, projects, records, shell):
            root = Path(directory)
            fixtures.FumeQtExcelTests.prepare(gui)
            row = gui._process_rows["fume"][0]
            fixtures.FumeQtExcelTests.fill(row)
            catalog = SQLiteCatalogRepository(root / "catalog.sqlite")
            # Canonical has a separate C.1 tar parameter, not a P04A binding.
            self.assertFalse(any(
                parameter.parameter_id == "CAR-PAR-P04A-FCH"
                for parameter in catalog.list_parameters()
            ))
            tar = next(
                factor for factor in catalog.list_factors()
                if factor.factor_id == "tar_carbon_content_gbt32151_34_c1"
            )
            for number in ("0.02", str(tar.value)):
                with self.subTest(number=number):
                    row["fields"]["fch"].setText(number)
                    gui_input = gui._input(increment=False)
                    source = root / ("fch-" + number + ".xlsx")
                    generated = fixtures.FumeQtExcelTests.workbook(root, [(
                        1000, 1000, 40, Decimal(number), 100, 1,
                        "source", "stack", "segment",
                        "2025-01-01 00:00:00", "2025-01-02 00:00:00", "d",
                    )])
                    generated.replace(source)
                    preview = fixtures.FumeQtExcelTests.preview(gui, shell, source)
                    unit = preview.units[0]
                    self.assertTrue(unit.can_calculate, unit.errors)
                    self.assertTrue(any(
                        warning.code == "EXB01_SOURCE_REFERENCE_MISSING"
                        and warning.location == "B.6!D3"
                        for warning in unit.warnings
                    ))
                    before = len(records.list_all())
                    for value in (gui_input, unit.input_value):
                        parameter = value.fume_segments[0].measurements.fch
                        self.assertEqual(parameter.value, Decimal(number))
                        self.assertEqual(parameter.unit, "tC/GJ")
                        self.assertIs(parameter.source_kind, ParameterSourceKind.USER_DEFINED)
                        self.assertIsNone(parameter.factor_id)
                        self.assertIsNone(parameter.source_id)
                        self.assertIsNone(parameter.source_version)
                        outcome = CarbonAccountingUseCase(gui.calculator, records).calculate(value)
                        self.assertTrue(outcome.successful, outcome.problems)
                        snapshots = [
                            snapshot for snapshot in outcome.parameter_snapshots
                            if snapshot.value_used == Decimal(number)
                            and snapshot.unit_used == "tC/GJ"
                        ]
                        self.assertEqual(len(snapshots), 1)
                        self.assertIsNone(snapshots[0].factor_id)
                        self.assertIsNone(snapshots[0].source_id)
                        self.assertIsNone(snapshots[0].source_version)
                    self.assertEqual(len(records.list_all()), before + 2)

    def test_gui_missing_fch_stays_missing_and_cannot_generate_record(self):
        with tempfile.TemporaryDirectory() as directory, self.fresh_page(
            Path(directory)
        ) as (gui, projects, records, shell):
            fixtures.FumeQtExcelTests.prepare(gui)
            row = gui._process_rows["fume"][0]
            fixtures.FumeQtExcelTests.fill(row)
            row["fields"]["fch"].clear()
            value = gui._input(increment=False)
            self.assertIsNone(value.fume_segments[0].measurements.fch)
            outcome = CarbonAccountingUseCase(gui.calculator, records).calculate(value)
            self.assertFalse(outcome.successful)
            self.assertEqual(len(records.list_all()), 0)
