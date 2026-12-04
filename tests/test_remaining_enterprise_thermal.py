"""已映射的热量公式经年度入口计算、冻结，并兼容原 GJ 模板。"""
import json
import tempfile
import unittest
from decimal import Decimal, ROUND_DOWN, localcontext
from pathlib import Path

from openpyxl import load_workbook
from packages.application.enterprise_accounting import EnterpriseCalculator, EnterpriseInput
from packages.application.enterprise_workbook import (
    LEGACY_ENTERPRISE_TEMPLATE, read_enterprise_template, template_tables, write_enterprise_template,
)
from packages.standards.remaining_enterprise import COATINGS, ENTERPRISES, LANDFILL
from tests.test_remaining_annual_boundaries import ZERO_LANDFILL


HEADER = {"year": "2026", "enterprise_name": "热力合成算例", "scope_confirmed": True}
HOT = {"heat_method": "热水", "thermal_mass": "100", "temperature": "80", "factor": "0.05"}


def annual(model, tables):
    header = HEADER if model.standard_id != COATINGS else {**HEADER, "shared_recovery_unallocated": "否"}
    if model.standard_id == LANDFILL:
        tables = {**tables, "landfill_methane": [ZERO_LANDFILL]}
    return model.calculate_enterprise(model.prepare_enterprise(header, tables))


class RemainingEnterpriseThermalTests(unittest.TestCase):
    def test_each_mapped_heat_terminal_uses_actual_standard_direction(self):
        expected_parts = set(range(29, 34)) | set(range(35, 41)) | set(range(42, 52)) | {12, 14, 17, 18, 19, 20, 24, 28, 54}
        version_three_parts = {31, 32, 42, 43, 44, 49, 50, 51, 54}
        self.assertEqual({int(k.split("_")[2]) for k, v in ENTERPRISES.items() if v.heat_terminals}, expected_parts)
        checked = 0
        for sid, model in ENTERPRISES.items():
            _, _, part, edition = sid.split("_")
            part = int(part)
            version = 3 if part in version_three_parts else 2 if part in expected_parts else 1
            self.assertEqual(model.algorithm_version, f"GBT-32151-{part}-{edition}-ENTERPRISE-{version}", sid)
            if model.heat_terminals:
                self.assertEqual(model.FORM_SPEC["field_choices"]["heat_method"],
                                 ("热水", "已知蒸汽焓", "干饱和蒸汽", "过热蒸汽"))
            for key in model.heat_terminals:
                with self.subTest(sid=sid, key=key):
                    result = annual(model, {key: [HOT]})
                    signed = "-1.25604" if key in ("sold_heat", "heat_out") else "1.25604"
                    self.assertEqual(Decimal(result["total_tco2e"]), Decimal(signed))
                    self.assertIn("hot_water", result["rule_ids"])
                    self.assertIn(key, result["rule_ids"])
                    heat, = (p for p in result["parameter_snapshots"] if p["key"] == "heat_gj")
                    self.assertEqual(Decimal(heat["value"]), Decimal("25.1208"))
                    self.assertEqual(heat["selection_method"], "DERIVED")
                    checked += 1
        self.assertEqual(checked, 56)

    def test_if97_and_known_enthalpy_snapshot(self):
        model = ENTERPRISES["gbt_32151_39_2025"]
        for name, extra in (("干饱和蒸汽", {}), ("过热蒸汽", {"temperature": "300"})):
            with self.subTest(name=name):
                row = {"heat_method": name, "thermal_mass": "10", "pressure": "1", "factor": "0.1", **extra}
                with localcontext() as caller:
                    caller.prec = 4
                    caller.rounding = ROUND_DOWN
                    result = annual(model, {"heat_in": [row]})
                parameters = {p["key"]: p for p in result["parameter_snapshots"]}
                h = parameters["enthalpy"]
                self.assertEqual(h["source"], "Python CoolProp IF97 backend")
                self.assertEqual(h["version"], "8.0.0")
                self.assertTrue(h["revision"] and h["phase"] and h["location"] and h["property_profile"])
                self.assertEqual(h["selection_method"], "DERIVED")
                self.assertEqual(h["pressure_mpa"], "1")
                expected = (Decimal(h["value"]) - Decimal("83.74")) / 100
                self.assertEqual(Decimal(parameters["heat_gj"]["value"]), expected)
                self.assertEqual(Decimal(result["total_tco2e"]), expected / 10)
                known = {"heat_method": "已知蒸汽焓", "thermal_mass": "10", "enthalpy": h["value"], "factor": "0.1"}
                self.assertEqual(annual(model, {"heat_in": [known]})["total_tco2e"], result["total_tco2e"])

    def test_formal_parameter_and_calculation_evidence(self):
        sid = "gbt_32151_18_2024"
        row = {"heat_method": "过热蒸汽", "thermal_mass": "10", "pressure": "1",
               "temperature": "300", "factor": "0.1", "factor_factor_basis": "供热方：合成热力示例 HEAT-01"}
        canonical = EnterpriseInput.make(sid, "demo.heat", HEADER, {"bought_heat": [row]})
        outcome = EnterpriseCalculator(sid).calculate(canonical)
        self.assertTrue(outcome.successful, outcome.problems)
        frozen = {p.parameter_id: p for p in outcome.parameter_snapshots}
        self.assertEqual(frozen["enthalpy"].selection_method.value, "DERIVED")
        self.assertEqual(frozen["enthalpy"].source_version, "8.0.0")
        self.assertEqual(frozen["heat_gj"].unit_used, "GJ")
        self.assertIn("steam_superheated", outcome.evidence.effective_rule_ids)
        provenance = json.loads(outcome.evidence.provenance_snapshot_json)
        h, = (p for p in provenance["parameters"] if p["key"] == "enthalpy")
        self.assertEqual(h["temperature_c"], "300")
        self.assertEqual(h["source"], "Python CoolProp IF97 backend")
        self.assertTrue(h["location"] and h["phase"] and h["property_profile"])

    def test_direct_gj_and_cross_component_checks(self):
        model = ENTERPRISES["gbt_32151_38_2024"]
        self.assertEqual(Decimal(annual(model, {"heat_in": [{"amount": 2, "factor": "0.04"}]})["total_tco2e"]),
                         Decimal("0.08"))
        for tables in (
            {"heat_in": [dict(HOT, amount=2)]}, {"heat_in": [dict(HOT, pressure=1)]},
            {"heat_in": [dict(HOT, heat_method="")]}, {"heat_in": [dict(HOT, heat_method="过热蒸汽")]},
            {"heat_in": [HOT], "verified_components": [{"heat_in": 1}]},
            {"power_in": [HOT]}, {"heat_in": [dict(HOT, factor="")]},
        ):
            with self.subTest(tables=tables), self.assertRaises(ValueError):
                annual(model, tables)
        cross = {"heat_in": [dict(HOT, accounting_unit="甲")],
                 "verified_components": [{"accounting_unit": "乙", "heat_in": 3}]}
        self.assertEqual(Decimal(annual(model, cross)["total_tco2e"]), Decimal("4.25604"))

    def test_exact_old_and_new_workbook_headings(self):
        model = ENTERPRISES["gbt_32151_18_2024"]
        spec = model.FORM_SPEC
        key = "bought_heat"
        old = dict(spec, tables={k: (label, spec["legacy_table_fields"].get(k, fields))
                                 for k, (label, fields) in spec["tables"].items()})
        cols = [f[0] for f in spec["tables"][key][1]]
        self.assertEqual(cols[-6:], ["heat_method", "thermal_mass", "temperature", "pressure", "enthalpy", "source_note"])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "热力.xlsx"
            for form, data, expected in ((old, {"quantity": "10", "factor": "0.05"}, "0.5"), (spec, HOT, "1.25604")):
                write_enterprise_template(path, model.standard_id, form)
                _, title, _, headings = next(t for t in template_tables(form) if t[0] == key)
                workbook = load_workbook(path)
                if form is old:
                    workbook["_template"]["A1"] = LEGACY_ENTERPRISE_TEMPLATE
                    for _, legacy_title, _, legacy_fields in template_tables(old):
                        legacy_sheet = workbook[legacy_title]
                        if legacy_sheet.max_column > len(legacy_fields):
                            legacy_sheet.delete_cols(len(legacy_fields) + 1, legacy_sheet.max_column - len(legacy_fields))
                validations = workbook[title].data_validations.dataValidation
                if form is spec:
                    selection, = validations
                    column = workbook[title].cell(3, cols.index("heat_method") + 1)
                    self.assertIn(column.coordinate, selection.sqref)
                    self.assertEqual(selection.type, "list")
                    self.assertEqual(selection.formula1, '"热水,已知蒸汽焓,干饱和蒸汽,过热蒸汽"')
                    self.assertTrue(selection.allow_blank)
                else:
                    self.assertEqual(validations, [])
                for i, f in enumerate(headings, 1):
                    if f[0] in data:
                        workbook[title].cell(3, i, data[f[0]])
                workbook.save(path)
                workbook.close()
                _, tables = read_enterprise_template(path, model.standard_id, spec)
                self.assertEqual(Decimal(annual(model, tables)["total_tco2e"]), Decimal(expected))
            workbook = load_workbook(path)
            workbook[title].cell(2, cols.index("thermal_mass") + 1, "错误单位（kg）")
            workbook.save(path)
            workbook.close()
            with self.assertRaises(ValueError):
                read_enterprise_template(path, model.standard_id, spec)
