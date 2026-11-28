"""Independent annual closing examples; synthetic factors, real clause-dependent boundaries."""
from copy import deepcopy
from decimal import Decimal, localcontext
import unittest

from packages.standards.industry_primary_enterprises import ENTERPRISES


def engine(part):
    return ENTERPRISES[f"gbt_32151_{part}_2024"]


def line(activity_id, source, method, **values):
    return dict(activity_id=activity_id, source=source, method=method, values=values)


def year_input(part, rows, disclosures=(), **conditions):
    conditions = {"has_other_standard_emissions": False, **conditions}
    if part == 23:
        conditions.setdefault("contracted_operations_reviewed", True)
    if part == 22:
        conditions.setdefault("has_biogas_flare", False)
    involved = {r["source"] for r in rows}
    return dict(year=2026, enterprise_name="独立算例", scope_confirmed=True, conditions=conditions,
                source_statuses={s: "present" if s in involved else "absent" for s in engine(part).sources},
                rows=rows, disclosures=list(disclosures))


ENERGY_ROWS = [
    line("购电", "purchased_power", "metered", energy="3", factor=".42"),
    line("售电", "exported_power", "metered", energy="2", factor=".37"),
    line("购热", "purchased_heat", "metered", energy="8", factor=".075"),
    line("售热", "exported_heat", "metered", energy="5", factor=".06"),
]
FOUND = [
    line("炉用气", "fuel", "measured_mass", mass=2, lhv=40, factor=".07"),
    line("废钢", "metal_input", "casting_raw", mass=6, factor=".24"),
    line("树脂库存", "pouring_auxiliary", "inventory", purchased=16, opening="3.5", closing=5, other=2, sold="3.5", factor=".25"),
    line("铸件", "retained_castings", "inventory", sold=18, opening=3, closing=6, factor=".05"),
] + ENERGY_ROWS
ANIMALS = [
    line("短期肉猪肠道", "enteric", "short_cycle", animals=730, days=90, factor=3),
    line("粪便甲烷", "manure_ch4", "annual_stock", stock=180, factor=2),
    line("粪便氧化亚氮", "manure_n2o", "annual_stock", stock=180, direct=".18", indirect=".02", gwp=280),
    line("厨房自用沼气", "biogas_self", "recovered", volume=".5", methane_pct=50),
    line("外供沼气", "biogas_supplied", "recovered", volume=".25", methane_pct=40),
]
FARM = [
    line("水稻甲烷", "rice", "rice_ch4", area=24, factor=50, gwp=30),
    line("施入氮肥", "fertilizer", "mineral", mass=80, nitrogen_pct=35, direct_factor=".02",
         volatile_pct=25, volatile_factor=".02", leached_pct=10, leached_factor=".03", gwp=280),
    line("外包农机燃料", "fuel", "measured_mass", mass=".5", lhv=40, factor=".1"),
    line("租赁泵站用电", "purchased_power", "metered", energy=1, factor=".5"),
]
FOOD = [
    line("碳酸盐批1", "carbonates", "carbonates", mass="2.5", purity=80, factor=".4"),
    line("工业二氧化碳", "co2_feedstock", "industrial", consumed=12, loss="2.5"),
    line("发酵原料", "co2_feedstock", "fermentation", consumed=20),
    line("空分来源", "co2_feedstock", "air_separation", consumed=10),
    line("厌氧池", "wastewater", "water_balance",
         volume=400, inlet="1.1", outlet=".35", sludge=50, capacity=".4", correction=".5", recovered=10),
] + ENERGY_ROWS
GOLDENS = {21: (FOUND, "9.06"), 22: (ANIMALS, "28.64745"), 23: (FARM, "383.46"), 25: (FOOD, "3.036")}


class RegionalEnterpriseTests(unittest.TestCase):
    def test_four_full_balance_vectors_and_source_totals(self):
        for part, (rows, expected) in GOLDENS.items():
            with self.subTest(part=part):
                request = year_input(part, deepcopy(rows))
                before = deepcopy(request)
                with localcontext() as ambient:
                    ambient.prec = 3
                    result = engine(part).calculate_enterprise(request)
                self.assertEqual(request, before)
                self.assertEqual(Decimal(result["total_tco2e"]), Decimal(expected))
                self.assertEqual(sum(Decimal(a["amount"]) for a in result["lines"]), Decimal(expected))
                self.assertEqual(set(result["source_totals"]), set(request["source_statuses"]))
                self.assertEqual(result["input_snapshot"], before)
                self.assertEqual(result["standard_id"], engine(part).standard_id)

    def test_food_wastewater_paths_and_recovery_cannot_produce_credit(self):
        direct = line("池1", "wastewater", "measured_cod", cod=300, sludge=50, factor=".2", recovered=10)
        indirect = FOOD[4]
        for row in (direct, indirect):
            actual = engine(25).calculate_enterprise(year_input(25, [row]))
            self.assertEqual(Decimal(actual["total_tco2e"]), Decimal("1.116"))
            with self.assertRaises(ValueError):
                engine(25).calculate_enterprise(year_input(25, [row | {"values": row["values"] | {"recovered": 51}}]))
        with self.assertRaises(ValueError):
            engine(25).calculate_enterprise(year_input(25, [direct, indirect | {"activity_id": "池1"}]))

    def test_ineligible_raw_co2_neither_emits_nor_creates_deduction(self):
        res = engine(25).calculate_enterprise(year_input(25, FOOD[2:4]))
        self.assertTrue(all(Decimal(r["amount"]) == 0 for r in res["lines"]))
        self.assertEqual(Decimal(res["total_tco2e"]), 0)
        with self.assertRaises(ValueError):
            engine(25).calculate_enterprise(year_input(25, [line("未知来源", "co2_feedstock", "unknown", consumed=60)]))

    def test_flare_and_other_standard_emissions_block_full_balance(self):
        for part, (rows, _) in GOLDENS.items():
            with self.subTest(part=part), self.assertRaises(ValueError):
                engine(part).calculate_enterprise(year_input(part, rows, has_other_standard_emissions=True))
        with self.assertRaisesRegex(ValueError, "火炬"):
            engine(22).calculate_enterprise(year_input(22, ANIMALS, has_biogas_flare=True))
        with self.assertRaisesRegex(ValueError, "外包|租赁"):
            engine(23).calculate_enterprise(year_input(23, FARM, contracted_operations_reviewed=False))

    def test_fertilizers_require_all_three_nitrous_oxide_routes_and_distinct_gas_gwp(self):
        fertilizer = deepcopy(FARM[1])
        del fertilizer["values"]["leached_factor"]
        with self.assertRaises(ValueError):
            engine(23).calculate_enterprise(year_input(23, [fertilizer]))
        biomass = deepcopy(ANIMALS)
        biomass[3]["values"]["gwp"] = 29
        with self.assertRaisesRegex(ValueError, "GWP|潜势"):
            engine(22).calculate_enterprise(year_input(22, biomass))

    def test_form_uses_source_name_and_ruminant_feed_energy(self):
        for part in (21, 22, 23, 25):
            e = engine(part)
            for source, methods in e.methods.items():
                for method in methods:
                    self.assertTrue(e.FORM_SPEC["tables"][f"{source}__{method.key}"][0].startswith(e.sources[source]))
        feed = line("反刍牛群", "enteric", "ruminant_feed", stock=1000, dry_matter="3.71", methane_pct=5)
        self.assertEqual(Decimal(engine(22).calculate_enterprise(year_input(22, [feed]))["total_tco2e"]),
                         Decimal("626.28525"))

    def test_required_recovery_gwp_and_optional_enteric_gwp_keep_clause_specific_basis(self):
        enteric = line("羊群", "enteric", "annual_stock", stock=1000, factor=1, gwp=28)
        recovered = line("外供", "biogas_supplied", "recovered", volume="1", methane_pct="50")
        result = engine(22).calculate_enterprise(year_input(22, [enteric, recovered]))
        # 1 tonne CH4 * 28 minus 0.335 tonnes CH4 * 27.9.
        self.assertEqual(Decimal(result["total_tco2e"]), Decimal("18.6535"))
        inconsistent = line("第二羊群", "enteric", "annual_stock", stock=10, factor=1, gwp=29)
        with self.assertRaisesRegex(ValueError, "全球变暖潜势"):
            engine(22).calculate_enterprise(year_input(22, [enteric, inconsistent]))

    def test_straw_roots_and_organic_n_share_the_full_field_chain(self):
        rates = dict(direct_factor=".1", volatile_pct=0, volatile_factor=0, leached_pct=0, leached_factor=0, gwp=280)
        # Crop residue nitrogen = 0.36 tN after all surface residue is removed.
        # Organic fertilizer nitrogen = 2.4 tN. Combined N2Oe = 2.76 * .1 * 44/28 * 280.
        rows = [
            line("根氮", "fertilizer", "residue", yield_t=120, harvest_index=40, nitrogen_pct=2, return_pct=0, root_shoot=".1", **rates),
            line("有机肥", "fertilizer", "organic", mass=120, nitrogen_pct=2, **rates),
        ]
        self.assertEqual(Decimal(engine(23).calculate_enterprise(year_input(23, rows))["total_tco2e"]), Decimal("121.44"))

    def test_company_deductions_and_supplemental_only_green_power_ccus(self):
        extras = [dict(label="绿电合同", kind="green_power", value="2"),
                  dict(label="封存项目", kind="ccus", value="16"),
                  dict(label="外协加工", kind="outsourcing", value="外协机加工")]
        result = engine(21).calculate_enterprise(year_input(21, FOUND, extras))
        self.assertEqual(Decimal(result["total_tco2e"]), Decimal("9.06"))
        self.assertEqual(len(result["separate_information"]), 3)
        self.assertEqual(Decimal(result["deduction_tco2e"]), Decimal("2.09"))
        with self.assertRaises(ValueError):
            engine(21).calculate_enterprise(year_input(21, FOUND, [dict(label="矛盾", kind="green_power", value=4)]))

    def test_missing_source_or_duplicate_rows_do_not_create_partial_company(self):
        for part, (rows, _) in GOLDENS.items():
            case = year_input(part, rows)
            statuses = dict(case["source_statuses"])
            del statuses["exported_heat"]
            scenarios = (case | {"rows": []}, case | {"source_statuses": statuses}, case | {"rows": rows + [rows[0]]})
            for scenario in scenarios:
                with self.subTest(part=part), self.assertRaises(ValueError):
                    engine(part).calculate_enterprise(scenario)



    def test_mandatory_and_default_gwp_are_distinct_and_auditable(self):
        food = engine(25).calculate_enterprise(year_input(25, [FOOD[4]]))
        chosen = [v for v in food["parameter_snapshots"] if v["key"] == "gwp"]
        self.assertEqual(chosen[0]["selection_method"], "STANDARD_REQUIRED")
        self.assertEqual(chosen[0]["value"], "27.9")
        self.assertIn("5.2.4.1", chosen[0]["location"])
        self.assertTrue(chosen[0]["official_url"])
        with self.assertRaisesRegex(ValueError, "27.9"):
            bad = FOOD[4] | {"values": FOOD[4]["values"] | {"gwp": 30}}
            engine(25).calculate_enterprise(year_input(25, [bad]))

        rice = deepcopy(FARM[0])
        del rice["values"]["gwp"]
        res = engine(23).calculate_enterprise(year_input(23, [rice]))
        self.assertEqual(Decimal(res["total_tco2e"]), 30)
        default = next(p for p in res["parameter_snapshots"] if p["key"] == "gwp")
        self.assertEqual(default["selection_method"], "SYSTEM_RECOMMENDED")
        self.assertEqual(default["value"], "25")
        self.assertEqual(default["source_id"], "SRC-32151-23-2024")
        custom = engine(23).calculate_enterprise(year_input(23, [FARM[0]]))
        manual = next(p for p in custom["parameter_snapshots"] if p["key"] == "gwp")
        self.assertEqual(manual["selection_method"], "MANUAL_OVERRIDE")
        self.assertEqual(manual["value"], "30")
        self.assertNotIn("official_url", manual)
