"""Independent boundary examples for all 34 additional editions."""
import unittest
from decimal import Decimal, localcontext

from packages.standards.remaining_enterprise import COATINGS, ENTERPRISES, LANDFILL, VERIFIED


# Each example uses 10 t fuel emissions, 20 t purchased electricity and 5 t
# purchased heat. When explicitly in the boundary, outputs are 3 t and 2 t.
PURCHASE_ONLY = {18, 20, 39, 51, 52, 54}
HEAT_OUTPUT_ONLY = {46}
HEADER = {"year": 2026, "scope_confirmed": True}
ZERO_LANDFILL = {"generated": "0", "flared": "0", "power": "0", "heat": "0", "purified": "0",
                 "oxidation": "0", "gwp": "28", "generation_basis": "全年及历史填埋量已核对（合成案例）"}


def required_boundary_data(sid, verified):
    header = dict(HEADER)
    tables = {VERIFIED: [verified]}
    if sid == COATINGS:
        header["shared_recovery_unallocated"] = "否"
    if sid == LANDFILL:
        tables["landfill_methane"] = [ZERO_LANDFILL]
    return header, tables


def boundary_example(part):
    if part == 19:
        return {"main": "10", "auxiliary": "20", "ancillary": "5"}, Decimal(35)
    if part <= 28:
        data = {"fuel": "10", "bought_power": "20", "bought_heat": "5"}
        if part not in PURCHASE_ONLY:
            data.update(sold_power="3", sold_heat="2")
    else:
        data = {"fuel": "10", "power_in": "20", "heat_in": "5"}
        if part not in PURCHASE_ONLY:
            data["heat_out"] = "2"
            if part not in HEAT_OUTPUT_ONLY:
                data["power_out"] = "3"
    return data, Decimal(35 if part in PURCHASE_ONLY else 33 if part in HEAT_OUTPUT_ONLY else 30)


class RemainingEnterpriseBoundaryTests(unittest.TestCase):
    def test_all_editions_use_their_own_accounting_boundary(self):
        self.assertEqual(len(ENTERPRISES), 34)
        for sid, definition in ENTERPRISES.items():
            with self.subTest(sid=sid):
                data, expected = boundary_example(int(sid.split("_")[2]))
                payload = definition.prepare_enterprise(*required_boundary_data(sid, data))
                with localcontext() as ambient:
                    ambient.prec = 2
                    result = definition.calculate_enterprise(payload)
                self.assertEqual(Decimal(result["total_tco2e"]), expected)
                self.assertEqual(result["standard_id"], sid)
                self.assertEqual(result["secondary_results"][0]["amount"], str(expected))
                self.assertEqual(len(result["lines"]), len(data) + (sid == LANDFILL))

    def test_separate_units_are_added_after_deductions(self):
        definition = ENTERPRISES["gbt_32151_46_2024"]
        rows = [{"accounting_unit": "甲", "heat_in": "4.25", "heat_out": "1.05"},
                {"accounting_unit": "乙", "heat_in": "1.25", "heat_out": "3.65"}]
        result = definition.calculate_enterprise(definition.prepare_enterprise(HEADER, {VERIFIED: rows}))
        self.assertEqual(Decimal(result["total_tco2e"]), Decimal("0.80"))
        self.assertEqual([Decimal(v["amount"]) for v in result["secondary_results"]],
                         [Decimal("3.20"), Decimal("-2.40")])
        self.assertEqual([v["direction"] for v in result["lines"]].count("扣减"), 2)

    def test_same_subtotal_cannot_be_adopted_twice_or_combined_with_details(self):
        definition = ENTERPRISES["gbt_32151_3_2015"]
        purchased = next(key for key, field in definition.postings.items() if field == "bought_power")
        formula = definition.rules[purchased]
        activity = {f.key: "2" for f in formula.fields}
        tables = {VERIFIED: [{"bought_power": "4"}], purchased: [activity]}
        with self.assertRaisesRegex(ValueError, "一种录入方式"):
            definition.calculate_enterprise(definition.prepare_enterprise(HEADER, tables))
        for rows, reason in (([{"fuel": "0"}, {"fuel": "0"}], "重复"),
                             ([{"label": "只有行名"}], "分项量"),
                             ([{"fuel": "0"}, {"accounting_unit": "车间", "fuel": "0"}], "单元")):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                definition.calculate_enterprise(definition.prepare_enterprise(HEADER, {VERIFIED: rows}))

    def test_source_optional_real_zero_and_unconfirmed_boundary(self):
        definition = ENTERPRISES["gbt_32151_39_2025"]
        result = definition.calculate_enterprise(definition.prepare_enterprise(HEADER, {VERIFIED: [{"fuel": "0"}]}))
        self.assertEqual(len(result["lines"]), 1)
        with self.assertRaisesRegex(ValueError, "确认"):
            definition.calculate_enterprise(definition.prepare_enterprise({"year": 2026}, {}))
        with self.assertRaises(ValueError):
            definition.prepare_enterprise(HEADER, {VERIFIED: [{"power_out": "4"}]})

    def test_optional_disclosures_stay_out_of_the_boundary_total(self):
        gypsum = ENTERPRISES["gbt_32151_39_2025"]
        result = gypsum.calculate_enterprise(gypsum.prepare_enterprise(HEADER, {
            VERIFIED: [{"fuel": "8"}], "reported_exports": [{"electricity": "150", "heat": "40"}],
        }))
        self.assertEqual(result["total_tco2e"], "8")
        self.assertEqual([r["amount"] for r in result["secondary_results"] if r["kind"] == "disclosure"],
                         ["150", "40"])
        heat = ENTERPRISES["gbt_32151_19_2024"]
        for output, target in (("2", "4"), ("0", None)):
            result = heat.calculate_enterprise(heat.prepare_enterprise({**HEADER, "output_value": output},
                                                {VERIFIED: [{"main": "8"}]}))
            self.assertEqual(result["total_tco2e"], "8")
            disclosures = [row["amount"] for row in result["secondary_results"] if row["kind"] == "disclosure"]
            self.assertEqual(disclosures, [target] if target else [])
            if not target:
                self.assertTrue(any("万元产值" in message for message in result["warnings"]))

    def test_furniture_methane_characterization_is_frozen_without_an_evidence_form(self):
        definition = ENTERPRISES["gbt_32151_20_2024"]
        key = "wastewater_removed_cod"
        values = {"cod": "1", "factor": "0.2"}
        result = definition.calculate_enterprise(definition.prepare_enterprise(HEADER, {key: [values]}))
        self.assertEqual(Decimal(result["total_tco2e"]), Decimal("4.2"))
        fixed = [p for p in result["parameter_snapshots"] if p.get("selection_method") == "STANDARD_REQUIRED"]
        self.assertTrue(any(p["value"] == "21" and p["source_id"] == "SRC-32151-20-2024" for p in fixed))

    def test_frozen_line_direction_matches_each_field_in_its_original_total(self):
        for sid, definition in ENTERPRISES.items():
            for field in definition.total_rule.fields:
                with self.subTest(edition=sid, component=field.key):
                    source = {f.key: "1" if f.key == field.key else "0" for f in definition.total_rule.fields}
                    expected = definition.total_rule.calculate(source)
                    header, tables = required_boundary_data(sid, {field.key: "1"})
                    if (sid, field.key) == (COATINGS, "process"):
                        with self.assertRaisesRegex(ValueError, "过程排放"):
                            definition.calculate_enterprise(definition.prepare_enterprise(header, tables))
                        continue
                    if (sid, field.key) == (LANDFILL, "landfill"):
                        with self.assertRaisesRegex(ValueError, "式（5）"):
                            definition.calculate_enterprise(definition.prepare_enterprise(header, tables))
                        continue
                    result = definition.calculate_enterprise(definition.prepare_enterprise(header, tables))
                    self.assertEqual(Decimal(result["total_tco2e"]), expected)
                    self.assertEqual(Decimal(result["lines"][0]["amount"]), expected)

    def test_same_activity_identifier_cannot_be_posted_twice(self):
        definition = ENTERPRISES["gbt_32151_3_2015"]
        rules = dict(definition.rules)
        tables = {}
        for component in ("bought_power", "bought_heat"):
            method = next(k for k, group in definition.postings.items() if group == component)
            tables[method] = [{"id": "设备甲", **{f.key: "2" for f in rules[method].fields}}]
        with self.assertRaisesRegex(ValueError, "重复"):
            definition.calculate_enterprise(definition.prepare_enterprise(HEADER, tables))

    def test_hfc23_destruction_and_residual_gas_are_frozen_together(self):
        definition = ENTERPRISES["gbt_32151_17_2023"]
        inputs = {"generated": "10", "recovered": "2", "destroyed": "7", "gwp": "100"}
        result = definition.calculate_enterprise(definition.prepare_enterprise(HEADER, {"hfc23_process": [inputs]}))
        self.assertEqual(Decimal(result["total_tco2e"]), Decimal("104.4"))
        self.assertTrue(any(row.get("selection_method") == "STANDARD_REQUIRED" for row in result["parameter_snapshots"]))
