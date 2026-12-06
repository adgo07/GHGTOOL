"""Full-enterprise hand cases for the four original oil, coal and chemical standards."""
from copy import deepcopy
from decimal import Decimal, localcontext
import importlib
import json
import unittest

SPECS = {"chemical":10, "coal":11, "refinery":15, "upstream":16}
BASE = dict(year=2026, enterprise_name="合成验收企业", scope_confirmed=True)


def run(industry, tables, **header):
    module = importlib.import_module(f"packages.standards.industry_{industry}_enterprise")
    return getattr(module, f"calculate_{industry}_enterprise")(
        module.prepare_enterprise(dict(BASE, **header), tables))


def total(result):
    return Decimal(result["total_tco2e"])


def carbon_rows():
    return [
        dict(flow_id="投入",direction="投入",amount="20",carbon=".6"),
        dict(flow_id="产品",direction="产品",amount="15",carbon=".5"),
        dict(flow_id="渣",direction="其他输出",amount="3",carbon=".5"),
    ]


class EnergyEnterpriseTests(unittest.TestCase):
    def test_refinery_separate_routes_signed_total_and_frozen_parameters(self):
        tables = {
            "fuel_gas":[dict(flow_id="燃料一",volume="4",carbon="3",oxidation_pct="75")],
            "normal_flare":[dict(flow_id="火炬一",volume="2",carbon="3",oxidation_pct="80",co2_pct="10")],
            "batch_catalyst":[dict(flow_id="再生一",mass="120",before_pct="30",after_pct="20",oxidation_pct="100")],
            "feed_solid":carbon_rows(),
            "recovered_co2_liquid":[dict(flow_id="回收一",mass="2",purity_pct="75")],
            "power_in":[dict(amount="12",factor=".25",source_note="合成")],
            "heat_out":[dict(amount="10",factor=".15")],
        }
        before = deepcopy(tables)
        result = run("refinery",tables)
        # 33 + 21.554 + 55 + 11 - 1.5 + 3 - 1.5
        self.assertEqual(total(result), Decimal("120.554"))
        self.assertEqual(sum(Decimal(row["amount"]) for row in result["lines"]),total(result))
        self.assertEqual(tables,before)
        tables["power_in"][0]["factor"] = "2"
        self.assertEqual(total(result), Decimal("120.554"))
        self.assertEqual(json.loads(json.dumps(result,allow_nan=False)),result)
        self.assertTrue(any(row["value"]==".25" or Decimal(row["value"])==Decimal(".25")
                            for row in result["parameter_snapshots"] if row["unit"]=="tCO₂/MWh"))

    def test_refinery_same_stream_cannot_be_both_flared_and_combusted(self):
        with self.assertRaises(ValueError):
            run("refinery",{
                "fuel_gas":[dict(flow_id="同股",volume="4",carbon="3",oxidation_pct="75")],
                "normal_flare":[dict(flow_id="同股",volume="2",carbon="3",oxidation_pct="80",co2_pct="10")],
            })

    def test_chemical_carbon_boundary_n2o_and_external_recovery(self):
        tables = {
            "feed_solid":carbon_rows(),
            "adipic_n2o":[dict(flow_id="己二酸",production=2000,formation=4,removal_pct=75,use_pct=80)],
            "recovered_co2_liquid":[dict(flow_id="外供",use="外供",mass="2",purity_pct=75)],
            "power_in":[dict(amount=12,factor=".25")],
        }
        result = run("chemical",tables,nitric_activity="否")
        self.assertEqual(total(result), Decimal("1004.5"))  # 11 + 3.2*310 -1.5 +3
        self.assertTrue(any(row["value"]=="310" for row in result["parameter_snapshots"]))
        tables["recovered_co2_liquid"][0]["use"]="现场自用"
        self.assertEqual(total(run("chemical",tables,nitric_activity="否")),Decimal("1006"))
        with self.assertRaises(ValueError):
            run("chemical",tables,nitric_activity="是")
        with self.assertRaises(ValueError):
            run("chemical",tables)

    def test_multiunit_internal_carbon_transfer_requires_reciprocal_rows(self):
        rows = [dict(flow_id="原料",unit_id="甲",direction="投入",amount=20,carbon=".6"),
                dict(flow_id="甲出",unit_id="甲",direction="产品",amount=10,carbon=".6",transfer_id="调拨"),
                dict(flow_id="乙入",unit_id="乙",direction="投入",amount=10,carbon=".6",transfer_id="调拨"),
                dict(flow_id="乙出",unit_id="乙",direction="产品",amount=12,carbon=".5")]
        self.assertEqual(total(run("chemical",{"feed_solid":rows},nitric_activity="否")),22)
        for variant in (rows[:-2]+rows[-1:], [*rows[:2],dict(rows[2],amount=9),rows[3]]):
            with self.assertRaises(ValueError):
                run("chemical",{"feed_solid":variant},nitric_activity="否")

    def test_upstream_fire_and_methane_each_characterized_once(self):
        tables = {
            "normal_flare":[dict(flow_id="火炬",volume=2,carbon=3,oxidation_pct=80,co2_pct=10,methane_pct=50)],
            "well_test_ch4":[dict(flow_id="井放空",flow=5000,hours=4,methane_pct=50)],
            "recovered_ch4":[dict(flow_id="收集",source_flow="井放空",volume=1,purity_pct=50,already_net="否")],
            "geologic_co2":[dict(flow_id="注入",injected=2,injected_pct=90,purchased=".5",purchased_pct=80)],
        }
        # 21.554 + (1.434 + 7.17 - 3.585)*28 - 27.678
        self.assertEqual(total(run("upstream",tables)),Decimal("134.408"))
        tables["recovered_ch4"][0]["already_net"]="是"
        with self.assertRaises(ValueError):
            run("upstream",tables)
        tables["recovered_ch4"][0].update(already_net="否",source_flow="其他井")
        with self.assertRaises(ValueError):
            run("upstream",tables)
        tables["recovered_ch4"][0].update(source_flow="井放空",volume=8)
        with self.assertRaises(ValueError):
            run("upstream",tables)

    def test_coal_mines_assignment_methane_treatment_and_true_zero(self):
        tables = {
            "mines":[dict(mine_id="甲",kind="井工",method="产量因子",coal=10000,ch4_factor=2,
                          co2_outburst="是",co2_factor=".05",post_activity="有",post_factor=".2"),
                     dict(mine_id="乙",kind="露天",method="产量因子",coal=1000,ch4_factor=1,
                          post_activity="无")],
            "treatment":[dict(mine_id="甲",flow_id="供热",route="供热",volume=1,methane_pct=50,
                              oxidation_pct=80,carbon=3)],
        }
        # Gross CH4 volume 2 + .2 + .1 = 2.3.  CO₂ fugitive .99.
        # Heat: new CO₂ 8.8; CH₄ removed .4 (10,000 Nm³).
        expected = Decimal("391.234")  # 1.9*7.17*28 + 8.8 + .99
        self.assertEqual(total(run("coal",tables,noncontinuous_annual="否")),expected)
        tables["mines"][0]["co2_factor"]=""
        with self.assertRaises(ValueError):
            run("coal",tables,noncontinuous_annual="否")
        tables["mines"][0].update(co2_outburst="否",co2_factor="")
        self.assertEqual(total(run("coal",tables,noncontinuous_annual="否")),expected-Decimal(".99"))
        with self.assertRaises(ValueError):
            run("coal",tables,noncontinuous_annual="是")

    def test_coal_measured_path_rejects_duplicate_factor_and_missing_drainage(self):
        tables = {
            "mines":[dict(mine_id="甲",kind="井工",method="连续实测",coal=1000,co2_outburst="否",
                          post_activity="无",drainage_present="是")],
            "ventilation":[dict(mine_id="甲",flow_id="风井",return_flow=5,return_pct="1.5",inlet_flow=4,inlet_pct=".5",hours=2)],
        }
        with self.assertRaises(ValueError):
            run("coal",tables,noncontinuous_annual="否")
        tables["extraction"]=[dict(mine_id="甲",flow_id="抽采",flow=6,methane_pct=50,hours=3)]
        self.assertEqual(total(run("coal",tables,noncontinuous_annual="否")),Decimal("1828.9236"))
        tables["mines"][0]["ch4_factor"]="3"
        with self.assertRaises(ValueError):
            run("coal",tables,noncontinuous_annual="否")

    def test_all_standards_reject_unconfirmed_scope_unknown_table_and_incomplete_row(self):
        for industry in SPECS:
            flag={"chemical":{"nitric_activity":"否"},"coal":{"noncontinuous_annual":"否"}}.get(industry,{})
            with self.subTest(industry=industry):
                with self.assertRaises(ValueError):
                    run(industry,{},scope_confirmed=False,**flag)
                with self.assertRaises(ValueError):
                    run(industry,{"other_standard":[]},**flag)
                with self.assertRaises(ValueError):
                    run(industry,{"power_in":[dict(amount=0)]},**flag)
                with localcontext() as c:
                    c.prec=3
                    r=run(industry,{"power_in":[dict(amount=40,factor="0.25000000000000000001")]},**flag)
                    self.assertEqual(total(r),Decimal("10.00000000000000000040"))

    def test_chemical_assigns_all_sources_to_accounting_units(self):
        tables = {"power_in":[dict(unit_id="公辅",amount=10,factor=".3")],
                  "feed_solid":[dict(flow_id="甲投",unit_id="甲",direction="投入",amount=10,carbon=".6")],
                  "heat_out":[dict(unit_id="公辅",amount=20,factor=".1")]}
        r = run("chemical",tables,nitric_activity="否")
        self.assertEqual({k:Decimal(v) for k,v in r["unit_totals"].items()},{"公辅":1,"甲":22})
        self.assertEqual(total(r),23)

    def test_heat_methods_share_water_and_steam_basis_and_check_method_selection(self):
        for sector in SPECS:
            header={"chemical":{"nitric_activity":"否"},"coal":{"noncontinuous_annual":"否"}}.get(sector,{})
            rows=[dict(flow_id="蒸汽",direction="购入",state="已知焓",quantity=2,enthalpy="2583.74",factor=".2"),
                  dict(flow_id="热水",direction="输出",state="热水",quantity=1,temperature=70,factor="1")]
            with self.subTest(sector=sector):
                self.assertEqual(total(run(sector,{"water_steam":rows},**header)),Decimal(".79066"))
                with self.assertRaises(ValueError):
                    run(sector,{"water_steam":[dict(rows[0],pressure=1)]},**header)

    def test_raw_fuel_quantity_and_gas_constituents(self):
        tables={"fuel_ncv_solid":[dict(flow_id="燃料",amount=4,ncv=20,carbon_intensity=".03",oxidation_pct=100)],
                "fuel_gas_components":[dict(flow_id="气体",component="甲烷",carbon_atoms=1,fraction_pct=50),
                                       dict(flow_id="气体",component="乙烷",carbon_atoms=2,fraction_pct=10)],
                "fuel_gas_composition":[dict(flow_id="气体",volume="2.24",oxidation_pct=100)]}
        # Carbon for gas is 2.24 * (.50 + 2*.10) * 12*10/22.4 = 8.4 t.
        self.assertEqual(total(run("refinery",tables)),Decimal("39.6"))
        tables["fuel_gas_components"][1]["fraction_pct"]=60
        with self.assertRaises(ValueError):
            run("refinery",tables)
        tables.pop("fuel_gas_composition")
        with self.assertRaises(ValueError):
            run("refinery",tables)

    def test_five_canonical_acceptance_files_recalculate(self):
        from pathlib import Path
        from packages.standards import grid_enterprise
        fixtures=json.loads((Path(__file__).resolve().parents[1]/"conformance/regional/energy_enterprise_forms.json").read_text(encoding="utf8"))
        self.assertEqual(len(fixtures),5)
        for key,case in fixtures.items():
            industry=next((name for name,part in SPECS.items() if key.split("_")[2]==str(part)),None)
            mod=importlib.import_module(f"packages.standards.industry_{industry}_enterprise") if industry else grid_enterprise
            calculator=getattr(mod,"calculate_"+(industry or "grid")+"_enterprise")
            with self.subTest(key=key):
                result=calculator(mod.prepare_enterprise(case["header"],case["tables"]))
                self.assertEqual(total(result),Decimal(case["expected"]))
                self.assertEqual(result,calculator(json.loads(json.dumps(result["input_snapshot"]))))

    def test_green_power_treated_by_its_own_standard(self):
        external = dict(flow_id="绿色电量",kind="外购",amount="20")
        tables={"power_in":[dict(amount=100,factor=".3")],"green_power":[external]}
        for sector in ("chemical","refinery","upstream"):
            extra={"nitric_activity":"否"} if sector=="chemical" else {}
            result=run(sector,tables,**extra)
            self.assertEqual(total(result),30)
            self.assertTrue(any(r["method"]=="green_power" and r["unit"]=="MWh" for r in result["trace"]))
            with self.assertRaises(ValueError):
                run(sector,{"green_power":[external]},**extra)
        coal={"noncontinuous_annual":"否"}
        rows=[dict(flow_id="直供",route="未并网直供",amount=10),dict(flow_id="市场",route="市场交易单列",amount=5,factor=".2",inclusion="并入总量")]
        result=run("coal",{"power_in":[dict(amount=90,factor=".3")],"nonfossil_power":rows},**coal)
        self.assertEqual(total(result),28)
        with self.assertRaises(ValueError):
            run("coal",{"nonfossil_power":[dict(rows[0],factor=".2")]},**coal)

    def test_external_industry_sources_do_not_disappear_from_enterprise(self):
        for sector in SPECS:
            with self.subTest(sector=sector), self.assertRaises(ValueError):
                run(sector,{"power_in":[dict(amount=1,factor=1)]},other_sector_sources="有")

    def test_coal_monitor_hours_and_independent_mine_recovery_balance(self):
        params = dict(noncontinuous_annual="否")
        mines = [dict(mine_id="实测矿",kind="井工",method="连续实测",coal=1000,co2_outburst="否",post_activity="无",drainage_present="否")]
        wind = dict(flow_id="一段",meter="风井甲",mine_id="实测矿",return_flow=1,return_pct=1,inlet_flow=1,inlet_pct=0,hours=5000)
        self.assertEqual(total(run("coal",{"mines":mines,"ventilation":[wind]},**params)),Decimal("10038"))
        with self.assertRaises(ValueError):
            run("coal",{"mines":mines,"ventilation":[wind,dict(wind,flow_id="二段")]},**params)
        mines += [dict(mine_id="小矿",kind="露天",method="产量因子",coal=1,ch4_factor=1,post_activity="无")]
        with self.assertRaises(ValueError):
            run("coal",{"mines":mines,"ventilation":[wind],"treatment":[dict(mine_id="小矿",flow_id="售出",route="外售",volume=4,methane_pct=10)]},**params)

    def test_gwp_branch_and_partial_market_purchase(self):
        rows={"extraction_vent":[dict(flow_id="场站",count=3,factor=".2")]}
        r=run("upstream",rows,authority_gwp="25",authority_rule="合成适用规则")
        self.assertEqual(total(r),Decimal("15"))
        self.assertTrue(any(p["value"]=="25" and p["source"]=="合成适用规则" for p in r["parameter_snapshots"]))
        with self.assertRaises(ValueError):
            run("upstream",rows,authority_gwp="25")
        with self.assertRaises(ValueError):
            run("chemical",{},nitric_activity="否",authority_gwp="25",authority_rule="测试")
        r=run("coal",{"nonfossil_power":[dict(flow_id="交易",route="市场交易单列",amount=100,factor=".3",inclusion="仅单列")]},noncontinuous_annual="否")
        self.assertEqual(total(r),0)
        self.assertTrue(any(q.get("included") is False and Decimal(q["physical_amount"])==30 for q in r["trace"]))

    def test_if97_semantics_frozen_in_annual_parameter_snapshots(self):
        import re
        row=dict(flow_id="蒸汽甲",direction="购入",state="干饱和蒸汽",quantity=1,pressure=1,factor=".2")
        result=run("refinery",{"water_steam":[row]})
        snap=next(p for p in result["parameter_snapshots"] if p["key"].endswith(".enthalpy"))
        self.assertEqual(snap["selection_method"],"DERIVED")
        self.assertEqual(snap["unit"],"kJ/kg")
        self.assertEqual(snap["pressure_mpa"],"1")
        self.assertTrue(re.search(r"[a-f0-9]{20}",snap["revision"]))
        self.assertAlmostEqual(Decimal(snap["value"]),Decimal("2777.12"),delta=Decimal(".1"))
        self.assertEqual(total(result),(Decimal(snap["value"])-Decimal("83.74"))/1000*Decimal(".2"))

    def test_grid_unknown_fields_do_not_hide_a_selected_alternative(self):
        from packages.standards import grid_enterprise as grid
        from tests.grid_enterprise_fixture import example_payload

        raw=example_payload()
        with self.assertRaises(ValueError):
            grid.calculate_grid_enterprise(dict(raw,sf6_gwp="1000"))
        with self.assertRaises(ValueError):
            grid.calculate_grid_enterprise(dict(raw,electricity_factor=dict(raw["electricity_factor"],factor=".1")))
