"""各行业的企业边界和物理物流算例。测试数据为手编，排放因子无官方含义。"""
from copy import deepcopy
from decimal import Decimal, localcontext
import unittest

from packages.standards.industry_existing_enterprises import ENTERPRISES


def method(part):
    year = {4: 2026, 5: 2026, 7: 2023, 8: 2023, 13: 2023, 41: 2024}[part]
    return ENTERPRISES[f"gbt_32151_{part}_{year}"]


FUEL = {"quantity": "10", "ncv": "12", "carbon_per_gj": ".025", "oxidation_pct": "100"}
POWER = {"bought_power": [{"quantity": "7", "factor": ".4"}],
         "sold_power": [{"quantity": "2", "factor": ".4"}]}
CLINKER = {"id": "k", "production_line": "一线", "clinker_t": "1000", "cao_pct": "60", "mgo_pct": "2"}
ALT = {"clinker_id": "k", "quantity": "100", "cao_pct": "40", "mgo_pct": "2"}


def calculate(part, tables, **header):
    implementation = method(part)
    payload = implementation.prepare_enterprise({"year": "2026", "scope_confirmed": True} | header, deepcopy(tables))
    return implementation.calculate_enterprise(payload)


class ExistingEnterpriseTests(unittest.TestCase):
    def test_industrial_silicon_raw_material_and_fuel_allocation(self):
        tables = POWER | {"fuel_solid": [FUEL | {"lot": "焦甲", "lot_used": "13"}],
            "reductant_measured": [{"quantity": 3, "carbon_pct": 60, "lot": "焦甲", "lot_used": 13}],
            "electrode": [{"quantity": 2, "factor": "3.2"}], "carbonate": [{"quantity": 12, "purity_pct": 80, "factor": ".5"}],
            "urea": [{"quantity": 3, "purity_pct": 50, "factor": ".7"}],
            "bought_steam_known": [{"quantity": 2, "enthalpy": "2583.74", "factor": ".1"}],
            "sold_heat": [{"quantity": 3, "factor": ".1"}]}
        result = calculate(41, tables)
        self.assertEqual(Decimal(result["total_tco2e"]), Decimal("32.05"))
        self.assertEqual(result["total_unit"], "tCO₂")
        self.assertTrue(any(p["key"] == "heat_gj" and Decimal(p["value"]) == 5 for p in result["parameter_snapshots"]))
        tables["reductant_measured"][0]["quantity"] = 4
        with self.assertRaises(ValueError):
            calculate(41, tables)

    def test_glass_enterprise_and_production_are_separate_and_green_purchases_are_not_deducted(self):
        tables = POWER | {"fuel_solid": [FUEL | {"production_line": "一线"}],
            "carbon_powder": [{"production_line": "一线", "quantity": 5, "carbon_pct": 90}],
            "carbonate_component": [{"production_line": "一线", "ore_t": 25, "component_pct": 80, "factor": ".42", "calcined_pct": 75}],
            "bought_heat": [{"quantity": 10, "factor": ".2"}], "sold_heat": [{"quantity": 4, "factor": ".2"}],
            "production_power": [{"production_line": "一线", "consumed": 100, "supplied_waste_heat": 20, "direct_renewable": 10, "factor": ".4"}]}
        result = calculate(7, tables, purchased_green_mwh=2, production_scope_confirmed=True)
        self.assertEqual(Decimal(result["total_tco2e"]), 37)
        self.assertEqual(Decimal(result["secondary_results"][0]["amount"]), Decimal("61.8"))
        self.assertEqual(Decimal(result["separate_items"]["purchased_green_mwh"]), 2)
        with self.assertRaises(ValueError):
            calculate(7, tables, purchased_green_mwh=30, production_scope_confirmed=True)
        tables.pop("production_power")
        with self.assertRaises(ValueError):
            calculate(7, tables, production_scope_confirmed=True)

    def test_cement_raw_oxide_contributions_and_generation_instead_of_station_supply(self):
        tables = POWER | {"fuel_solid": [FUEL | {"production_line": "一线"}], "clinker": [CLINKER], "alternative": [ALT],
            "production_power": [{"production_line": "一线", "consumed": 100, "generated_waste_heat": 25,
                                  "direct_renewable": 10, "factor": ".4"}]}
        result = calculate(8, tables, production_scope_confirmed=True)
        self.assertEqual(Decimal(result["total_tco2e"]), Decimal("472.8"))
        self.assertEqual(Decimal(result["secondary_results"][0]["amount"]), Decimal("496.8"))
        tables["alternative"][0] = ALT | {"clinker_id": "其他生产线"}
        with self.assertRaises(ValueError):
            calculate(8, tables, production_scope_confirmed=True)

    def test_cement_untested_alternative_is_explicit_and_nonclinker_plant_is_supported(self):
        result = calculate(8, {"clinker": [CLINKER | {"cao_pct": 56}], "alternative": [ALT | {"cao_pct": 0, "mgo_pct": 0}]})
        self.assertEqual(Decimal(result["total_tco2e"]), Decimal("462"))
        self.assertEqual(Decimal(calculate(8, POWER)["total_tco2e"]), 2)
        with self.assertRaises(ValueError):
            calculate(8, {"clinker": [CLINKER], "alternative": [{"clinker_id": "k", "quantity": 100}]})

    def test_coke_furnace_ownership_recycling_and_storage(self):
        tables = {"regular_feed": [{"oven": "常", "quantity": 100, "carbon_per_unit": ".6"}],
            "recovery_feed": [{"oven": "热", "quantity": 100, "carbon_per_unit": ".6"}],
            "coke_output": [{"oven": o, "quantity": 80, "carbon_per_unit": ".6"} for o in ("常", "热")],
            "recovered_oven_gas": [{"oven": "常", "quantity": 4, "carbon_per_unit": "1.5"}],
            "byproduct": [{"oven": "常", "quantity": 10, "carbon_per_unit": ".3"}],
            "oven_gas": [{"quantity": 2, "carbon_per_unit": "1.5", "oxidation_pct": 80, "from_oven": "常"}],
            "bought_heat": [{"quantity": 20, "factor": ".2"}], "sold_heat": [{"quantity": 5, "factor": ".2"}],
            "desulfurization": [{"quantity": 12, "purity_pct": 80, "factor": ".45", "conversion_pct": 95}],
            "recovered_gas": [{"quantity": ".1", "purity_pct": 80}]}
        result = calculate(13, tables)
        self.assertEqual(Decimal(result["total_tco2e"]), Decimal("69.3224"))
        tables["byproduct"][0]["oven"] = "热"
        with self.assertRaises(ValueError):
            calculate(13, tables)
        tables["byproduct"][0]["oven"] = "常"
        tables["oven_gas"][0]["quantity"] = 5
        with self.assertRaises(ValueError):
            calculate(13, tables)

    def test_coke_no_oil_temperature_route_and_real_if97_boundary(self):
        with self.assertRaises(ValueError):
            calculate(13, {"bought_oil": [{"mass": 10, "temperature": 150}]})
        r = calculate(13, {"bought_steam_superheated": [{"quantity": 1, "pressure": 1, "temperature": 210, "factor": ".1"}]})
        self.assertEqual(Decimal(r["total_tco2e"]), Decimal(".2768461163434935"))

    def test_aluminium_integrates_pfc_and_baking_once_and_blocks_ccus(self):
        tables = POWER | {"fuel_solid":[FUEL], "electrolysis_slope":[{"aluminium_t": 100, "anode_per_t": ".42",
            "sulfur_pct": 2, "ash_pct": 3, "aem": "2.5", "cf4_gwp": 6000, "c2f6_gwp": 9000}],
            "carbonate":[{"quantity": 5, "factor": ".4"}], "urea":[{"quantity": 3, "purity_pct": 50, "factor": ".7"}],
            "baking_balance":[{"batch":"甲","green_t":100,"green_carbon_pct":90,"packing_t":10,"packing_carbon_pct":80,
                               "baked_t":80,"baked_carbon_pct":90,"residue_t":2}]}
        r = calculate(4, tables, ccus="无")
        self.assertEqual(Decimal(r["total_tco2e"]), Decimal("419.688"))
        self.assertEqual(r["total_unit"], "tCO₂e")
        for header in ({}, {"ccus":"有"}):
            with self.subTest(header=header), self.assertRaises(ValueError):
                calculate(4, tables, **header)
        tables["baking_components"]=[{"batch":"甲","green_t":100,"hydrogen_pct":1,"baked_t":80,"tar_t":4,
                                     "packing_t":10,"sulfur_pct":2,"ash_pct":8}]
        with self.assertRaises(ValueError):
            calculate(4, tables, ccus="无")

    def test_steel_consumption_purchase_and_product_production_have_distinct_directions(self):
        # Fuel 97 t * 20 GJ/t * .03 tC/GJ * 44/12 = 213.4; purchased raw, flux, and retained carbon are separate.
        tables = POWER | {"fuel_stock_solid":[{"purchased":100,"opening":15,"closing":10,"other":3,"sold":5,
                                              "ncv":20,"carbon_per_gj":".03","oxidation_pct":100}],
            "flux_stock":[{"purchased":10,"opening":0,"closing":0,"other":0,"sold":0,"purity_pct":90,"factor":".4"}],
            "purchased_carbon_material":[{"material_kind":"废钢","quantity":5,"factor":".7"}],
            "stored_product":[{"sold":100,"opening":15,"closing":10,"factor":".08"}]}
        result=calculate(5,tables,electrode_overlap="无")
        self.assertEqual(Decimal(result["total_tco2e"]), Decimal("214.9"))
        self.assertEqual(result["total_unit"],"tCO₂e")
        with self.assertRaises(ValueError):
            calculate(5,tables,electrode_overlap="有")
        tables["purchased_carbon_material"][0]["material_kind"]="电极"
        with self.assertRaises(ValueError):
            calculate(5,tables,electrode_overlap="无")

    def test_every_enterprise_rejects_unconfirmed_boundary_duplicate_ids_and_missing_factors(self):
        for part in (4,5,7,8,13,41):
            header = {"ccus":"无"} if part==4 else {"electrode_overlap":"无"} if part==5 else {}
            with self.subTest(part=part):
                with self.assertRaises(ValueError):
                    calculate(part, POWER, scope_confirmed=False, **header)
                with self.assertRaises(ValueError):
                    calculate(part, {"bought_power":[{"id":"r","quantity":0}]}, **header)
                with self.assertRaises(ValueError):
                    calculate(part, {"bought_power":[{"id":"r","quantity":0,"factor":".4"}],
                                     "sold_power":[{"id":"r","quantity":0,"factor":".4"}]}, **header)
                with localcontext() as context:
                    context.prec=3
                    result=calculate(part, {"bought_power":[{"quantity":"1.23456","factor":".45"}]}, **header)
                self.assertEqual(Decimal(result["total_tco2e"]), Decimal(".555552"))
                self.assertTrue(result["input_snapshot"] and result["parameter_snapshots"])


    def test_steel_internal_gas_transfer_cancels_only_within_process_view(self):
        tables = POWER | {
            "process_in_solid":[{"process":"炼铁","quantity":10,"ncv":20,"carbon_per_gj":".03"}],
            "process_out_gas":[{"process":"炼铁","quantity":2,"ncv":100,"carbon_per_gj":".015"}],
            "process_in_gas":[{"process":"转炉炼钢","quantity":2,"ncv":100,"carbon_per_gj":".015"}],
            "process_generation_gas":[{"process":"自备机组","quantity":2,"ncv":100,"carbon_per_gj":".015","oxidation_pct":80}],
        }
        saved=calculate(5,tables,electrode_overlap="无",process_scope_confirmed=True)
        self.assertEqual(Decimal(saved["total_tco2e"]),2)
        self.assertEqual({r["label"]:Decimal(r["amount"]) for r in saved["secondary_results"]},
                         {"炼铁":11,"转炉炼钢":11,"自备机组 掺烧发电设施":Decimal("8.8")})
        tables["process_in_gas"][0]["process"]="精炼"
        with self.assertRaises(ValueError):
            calculate(5,tables,electrode_overlap="无",process_scope_confirmed=True)

    def test_nonfossil_electricity_is_based_on_declared_eligibility_and_no_proof_gate(self):
        zero={"quantity":10,"factor":0,"power_category":"已执行结算的市场化非化石电"}
        for part,header in ((4,{"ccus":"无"}),(5,{"electrode_overlap":"无"})):
            self.assertEqual(Decimal(calculate(part,{"bought_power":[zero]},**header)["total_tco2e"]),0)
            for fields in ({"power_category":"常规"},{"power_category":""},{"factor":".4"}):
                with self.subTest(part=part,case=fields), self.assertRaises(ValueError):
                    calculate(part,{"bought_power":[zero|fields]},**header)

    def test_cement_inventory_balance_and_auxiliary_activity_does_not_enter_clinker_total(self):
        clinker = {"id":"k","production_line":"一线","used":800,"dispatched":200,"opening":50,"closing":50,
                   "cao_pct":56,"mgo_pct":2}
        tables = {"fuel_solid":[FUEL], "clinker_inventory":[clinker],
                  "production_power":[{"production_line":"一线","consumed":0,"generated_waste_heat":0,
                                       "direct_renewable":0,"factor":".49"}]}
        saved=calculate(8,tables,production_scope_confirmed=True,alternative_fuel_note="另报的燃料",waste_note="另报废弃物")
        self.assertEqual(Decimal(saved["total_tco2e"]),473)
        self.assertEqual(Decimal(saved["secondary_results"][0]["amount"]),462)
        self.assertEqual(saved["separate_items"]["waste_note"],"另报废弃物")

    def test_cement_annex_e_rejects_duplicate_scope_and_invalid_percentage(self):
        common = {"material_name": "废橡胶", "quantity": "1", "factor": "1", "non_biogenic_pct": "30"}
        heat = common | {"ncv": "2"}
        for mass in (common, common | {"production_line": "一线"}):
            with self.assertRaisesRegex(ValueError, "重复填报"):
                calculate(8, {"alternative_fuel_heat": [heat], "alternative_fuel_mass": [mass]})
        with self.assertRaisesRegex(ValueError, "非生物质碳含量"):
            calculate(8, {"alternative_fuel_mass": [common | {"non_biogenic_pct": "101"}]})

    def test_cement_can_open_older_input_without_annex_e_tables(self):
        implementation = method(8)
        header = {"year": "2026", "scope_confirmed": True, "waste_note": "历史报告备注"}
        old = implementation.prepare_enterprise(header, POWER)
        for key in implementation.FORM_SPEC["legacy_omitted_tables"]:
            del old["tables"][key]
        result = implementation.calculate_enterprise(old)
        self.assertEqual(Decimal(result["total_tco2e"]), Decimal("2"))
        self.assertEqual(result["separate_items"]["waste_note"], "历史报告备注")
        self.assertNotIn("separate_information", result)

    def test_raw_source_ownership_and_historical_snapshots_survive_caller_edits(self):
        impl=method(41)
        tables={"bought_power":[{"id":"网电甲","quantity":10,"factor":".5","source_note":"版本甲"}]}
        canonical=impl.prepare_enterprise({"year":"2026","scope_confirmed":True},tables)
        saved=impl.calculate_enterprise(canonical)
        canonical["tables"]["bought_power"][0]["factor"]="2"
        tables["bought_power"][0]["source_note"]="版本乙"
        self.assertEqual(Decimal(saved["total_tco2e"]),5)
        self.assertEqual(saved["input_snapshot"]["tables"]["bought_power"][0]["factor"],".5")
        self.assertEqual(saved["parameter_snapshots"][0]["source"],"版本甲")

    def test_steam_heat_freezes_actual_property_engine_and_reference(self):
        saved=calculate(13, {"sold_steam_superheated":[{"quantity":1,"pressure":1,"temperature":210,"factor":".1"}]})
        h=next(p for p in saved["parameter_snapshots"] if p["key"]=="enthalpy")
        self.assertEqual(h["unit"],"kJ/kg")
        self.assertEqual(h["version"],"8.0.0")
        self.assertIn("IF97",h["property_profile"])
        self.assertEqual(Decimal(h["value"]),Decimal("2852.201163434935"))
        self.assertEqual(Decimal(saved["total_tco2e"]), Decimal("-.2768461163434935"))

    def test_ambiguous_electrodes_cannot_be_entered_in_the_self_produced_group(self):
        row={"purchased":0,"opening":1,"closing":0,"sold":0,"other":0,"factor":"3","origin":"自产"}
        self.assertEqual(Decimal(calculate(5,{"electrode_stock":[row]},electrode_overlap="无")["total_tco2e"]),3)
        for origin in ("外购","不详",""):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                calculate(5,{"electrode_stock":[row|{"origin":origin}]},electrode_overlap="无")
