"""Original-standard subcalculations for electricity and fossil-energy industries.

A formula returns one source, device, event or period in its declared unit.
All emission factors and characterization factors are explicit inputs. Constants
below are unit or substance-specific conversions from the cited equations.
"""
from __future__ import annotations

from decimal import Decimal

from .industry_formula import Field, Formula

CO2 = "tCO₂"
CO2E = "tCO₂e"
CH4 = "tCH₄"
N2O = "tN₂O"
CH4_VOLUME = "万Nm³ CH₄"
GAS = "万Nm³"
GAS_FLOW = "万Nm³/h"
CO2_DENSITY = Decimal("19.77")  # tCO₂ per 10,000 Nm³, where specified
CH4_DENSITY = Decimal("7.17")   # tCH₄ per 10,000 Nm³
MOLAR_VOLUME = Decimal("22.4")


def percent(key, label):
    return Field(key, label, "%", maximum="100")


def gwp(gas):
    return Field("gwp", f"{gas}全球变暖潜势", f"tCO₂e/t{gas}", exclusive_minimum=True)


def carbon_to_co2(carbon):
    # Stoichiometric transformation. Multiply before dividing to avoid an
    # intermediate rounded recurring 44/12 contaminating exact results.
    return carbon * 44 / 12


def fuel_mass(v):
    return carbon_to_co2(v["mass"] * v["carbon_pct"] * v["oxidation_pct"] / 10000)


def carbon_burned(v):
    return carbon_to_co2(v["volume"] * v["carbon"] * v["oxidation_pct"] / 100)


def fuel_energy(v):
    return carbon_to_co2(v["energy"] * v["carbon_intensity"] * v["oxidation_pct"] / 100)


def amount_times_factor(v):
    return v["amount"] * v["factor"]


def gas_recovery(v):
    return v["volume"] * v["purity_pct"] / 100 * CO2_DENSITY


def liquid_recovery(v):
    return v["mass"] * v["purity_pct"] / 100


def feed_balance(v):
    return carbon_to_co2(v["feed_carbon"] - v["product_carbon"] - v["other_carbon"])


def feed_formula(clause):
    return Formula("feed_carbon", "原料、产品及其他含碳输出的碳平衡", clause, (
        Field("feed_carbon", "原料投入合计碳量", "tC"),
        Field("product_carbon", "产品输出合计碳量", "tC"),
        Field("other_carbon", "其他含碳输出合计碳量", "tC"),
    ), CO2, feed_balance)


def combustion():
    oxidation = percent("oxidation_pct", "碳氧化率")
    return (
        Formula("fuel_mass", "固液燃料单项燃烧", "6.2.2 式（2）", (
            Field("mass", "燃料消耗量", "t"),
            percent("carbon_pct", "燃料碳质量分数"), oxidation,
        ), CO2, fuel_mass),
        Formula("fuel_gas", "气体燃料单项燃烧", "6.2.2 式（2）", (
            Field("volume", "标况燃料体积", GAS),
            Field("carbon", "单位标况体积含碳量", "tC/万Nm³"), oxidation,
        ), CO2, carbon_burned),
        Formula("fuel_energy", "按低位发热量折得的燃料热量计算燃烧排放", "6.2.2 式（2）、（4）", (
            Field("energy", "本燃料消耗量折得的低位热量", "GJ"),
            Field("carbon_intensity", "单位低位热量含碳量", "tC/GJ"), oxidation,
        ), CO2, fuel_energy),
    )


def power_heat(section, first):
    formulas = []
    for offset, (key, direction, carrier, unit) in enumerate((
        ("power_in", "购入", "电力", "MWh"), ("heat_in", "购入", "热力", "GJ"),
        ("power_out", "输出", "电力", "MWh"), ("heat_out", "输出", "热力", "GJ"),
    )):
        formulas.append(Formula(key, f"{direction}{carrier}对应的排放量",
            f"{section} 式（{first + offset}）", (
                Field("amount", f"{direction}{carrier}量", unit),
                Field("factor", f"适用的{direction}{carrier}排放因子", f"tCO₂/{unit}"),
            ), CO2, amount_times_factor))
    return tuple(formulas)


def co2_recovery(section, first, scope):
    return (
        Formula("recovered_co2_gas", f"{scope}二氧化碳（气态）", f"{section} 式（{first}）", (
            Field("volume", "合格回收气体的标况体积", GAS), percent("purity_pct", "二氧化碳摩尔分数"),
        ), CO2, gas_recovery),
        Formula("recovered_co2_liquid", f"{scope}二氧化碳（液态）", f"{section} 式（{first + 1}）", (
            Field("mass", "合格回收液体质量", "t"), percent("purity_pct", "二氧化碳质量分数"),
        ), CO2, liquid_recovery),
    )


def sf6_event(v):
    return (v["capacity_kg"] - v["recovered_kg"]) * v["gwp"] / 1000


def grid_loss(v):
    supply = v["on_grid_mwh"] + v["imports_mwh"] - v["exports_mwh"]
    return (supply - v["sales_mwh"]) * v["factor"]


GRID = (
    Formula("sf6_event", "单台设备检修或退役的六氟化硫排放", "5.2.2 式（2）", (
        Field("capacity_kg", "铭牌六氟化硫容量", "kg"), Field("recovered_kg", "实际回收量", "kg"),
        gwp("SF₆"),
    ), CO2E, sf6_event),
    Formula("grid_loss", "省级电网输配电损失对应的排放", "5.2.3 式（3）～（5）", (
        Field("on_grid_mwh", "电厂上网电量", "MWh"), Field("imports_mwh", "外省输入电量", "MWh"),
        Field("exports_mwh", "向外省输出电量", "MWh"), Field("sales_mwh", "终端用户售电量", "MWh"),
        Field("factor", "所在区域年平均供电排放因子", "tCO₂e/MWh"),
    ), CO2E, grid_loss),
)


def chemical_carbonate(v):
    return v["mass"] * v["purity_pct"] / 100 * v["factor"]


def adipic_n2o(v):
    remaining = 1 - v["removal_pct"] * v["use_pct"] / 10000
    return v["production"] * v["formation"] * remaining / 1000


def equivalent(v):
    return v["mass"] * v["gwp"]


CHEMICAL = combustion() + (
    feed_formula("6.2.3.2 式（8）"),
    Formula("carbonate", "发生二氧化碳释放的碳酸盐用量", "6.2.3.3 式（9）", (
        Field("mass", "该类释放二氧化碳的碳酸盐原料量", "t"), percent("purity_pct", "该碳酸盐组分纯度"),
        Field("factor", "纯组分排放因子", "tCO₂/t"),
    ), CO2, chemical_carbonate),
    Formula("adipic_n2o", "己二酸生产的氧化亚氮排放", "6.2.3.5 式（11）", (
        Field("production", "该工艺己二酸产量", "t"), Field("formation", "氧化亚氮生成因子", "kgN₂O/t"),
        percent("removal_pct", "去除效率"), percent("use_pct", "尾气处理设备使用率"),
    ), N2O, adipic_n2o),
    Formula("n2o_equivalent", "过程氧化亚氮换算二氧化碳当量", "6.2.3.1 式（5）、（7）", (
        Field("mass", "已核得的氧化亚氮排放量", N2O), gwp("N₂O"),
    ), CO2E, equivalent),
) + co2_recovery("6.2.4", 12, "回收且作为产品外供的") + power_heat("6.2.5", 14)


def ventilation(v):
    outgoing = v["return_flow"] * v["return_pct"]
    incoming = v["inlet_flow"] * v["inlet_pct"]
    return (outgoing - incoming) * v["hours"] / 100


def extraction(v):
    return v["flow"] * v["methane_pct"] * v["hours"] / 100


def production_factor(v):
    return v["coal"] * v["factor"] / 10000


def coal_factor_formula(key, title, clause):
    return Formula(key, title, clause, (
        Field("coal", "该类原煤产量", "t"), Field("factor", "相应的单位产量甲烷量", "Nm³ CH₄/t"),
    ), CH4_VOLUME, production_factor)


def methane_emissions(v):
    return (v["underground"] + v["surface"] + v["postmining"]) * CH4_DENSITY * v["gwp"]


def coal_co2(v):
    return v["coal"] * v["relative_co2"] * Decimal("1.98") / 1000


def methane_treated(v):
    return v["volume"] * v["methane_pct"] * v["oxidation_pct"] / 10000


def recovery_adjustment(v):
    added_co2 = v["used_co2"] + v["destroyed_co2"]
    avoided_ch4 = (v["used_ch4"] + v["destroyed_ch4"]) * CH4_DENSITY * v["gwp"]
    return added_co2 - avoided_ch4


COAL = combustion() + (
    Formula("ventilation", "连续通风监测的一个稳定时段", "6.2.3.2.2 式（7）", (
        Field("return_flow", "回风标况平均流量", GAS_FLOW), percent("return_pct", "回风甲烷体积分数"),
        Field("inlet_flow", "进风标况平均流量", GAS_FLOW), percent("inlet_pct", "进风甲烷体积分数"),
        Field("hours", "该时段长度", "h"),
    ), CH4_VOLUME, ventilation),
    Formula("extraction", "抽采管线一个时段的甲烷体积", "6.2.3.2.2 式（10）", (
        Field("flow", "瓦斯标况平均流量", GAS_FLOW), percent("methane_pct", "甲烷体积分数"),
        Field("hours", "该时段长度", "h"),
    ), CH4_VOLUME, extraction),
    coal_factor_formula("underground_factor", "井工原煤产量法", "6.2.3.2.3 式（11）"),
    coal_factor_formula("surface_factor", "露天原煤开采", "6.2.3.3 式（12）"),
    coal_factor_formula("postmining_factor", "矿后活动按瓦斯等级归集", "6.2.3.4 式（13）"),
    Formula("methane_equivalent", "已确定三类活动的甲烷逸散当量", "6.2.3.1 式（5）", (
        Field("underground", "井工开采甲烷", CH4_VOLUME), Field("surface", "露天开采甲烷", CH4_VOLUME),
        Field("postmining", "矿后甲烷", CH4_VOLUME), gwp("CH₄"),
    ), CO2E, methane_emissions),
    Formula("co2_fugitive", "井工开采二氧化碳逸散", "6.2.4 式（14）", (
        Field("coal", "该矿井原煤产量", "t"), Field("relative_co2", "二氧化碳相对涌出量", "Nm³ CO₂/t"),
    ), CO2, coal_co2),
    Formula("coal_gas_co2", "瓦斯发电、供热或销毁的燃烧排放", "6.2.5.2 式（17）", (
        Field("volume", "该途径瓦斯标况体积", GAS),
        Field("carbon", "除二氧化碳外的含碳量", "tC/万Nm³"), percent("oxidation_pct", "该途径碳氧化率"),
    ), CO2, carbon_burned),
    *(Formula(key, title, clause, (
        Field("volume", "该途径瓦斯标况体积", GAS), percent("methane_pct", "甲烷体积分数"),
        percent("oxidation_pct", "该途径的碳氧化率"),
    ), CH4_VOLUME, methane_treated) for key, title, clause in (
        ("methane_used", "瓦斯回收利用中的甲烷量", "6.2.5.3.2 式（20）"),
        ("methane_destroyed", "瓦斯销毁中的甲烷量", "6.2.5.3.3 式（21）"),
    )),
    Formula("recovery_adjustment", "回收利用和销毁的净排放调整量", "6.2.5 式（15）、（16）、（19）", (
        Field("used_co2", "利用途径产生的二氧化碳", CO2), Field("destroyed_co2", "销毁产生的二氧化碳", CO2),
        Field("used_ch4", "实际利用甲烷量", CH4_VOLUME), Field("destroyed_ch4", "实际销毁甲烷量", CH4_VOLUME),
        gwp("CH₄"),
    ), CO2E, recovery_adjustment),
) + power_heat("6.2.6", 22)

# The two petroleum standards use the same normal-flare CO₂ expression, but
# prescribe different abnormal-flare inputs and report different gases.
FLARE_CARBON = (
    Field("carbon", "火炬气中除二氧化碳外的含碳量", "tC/万Nm³"),
    percent("oxidation_pct", "火炬燃烧效率"), percent("co2_pct", "原气二氧化碳摩尔分数"),
)
FLARE_METHANE = (percent("methane_pct", "火炬气甲烷摩尔分数"), percent("oxidation_pct", "火炬燃烧效率"))
FLARE_VOLUME = (Field("volume", "本时段火炬气标况体积", GAS),)
FLARE_TIME = (Field("flow", "该事件平均标况流量", GAS_FLOW), Field("hours", "持续时间", "h"))


def flare_co2(volume, v):
    burned = carbon_to_co2(volume * v["carbon"] * v["oxidation_pct"] / 100)
    original_co2 = volume * v["co2_pct"] * CO2_DENSITY / 100
    return burned + original_co2


def flare_ch4(volume, v):
    return volume * v["methane_pct"] * (100 - v["oxidation_pct"]) * CH4_DENSITY / 10000


def normal_flare_co2(v):
    return flare_co2(v["volume"], v)


def normal_flare_ch4(v):
    return flare_ch4(v["volume"], v)


def abnormal_upstream_co2(v):
    return flare_co2(v["flow"] * v["hours"], v)


def abnormal_upstream_ch4(v):
    return flare_ch4(v["flow"] * v["hours"], v)


def abnormal_refinery_co2(v):
    return v["flow"] * v["hours"] * v["carbon_atoms"] * v["oxidation_pct"] * 44 * 10 / (100 * MOLAR_VOLUME)


def catalyst_batch(v):
    before = v["before_pct"] / 100
    after = v["after_pct"] / 100
    carbon_after = v["mass"] * (1 - before) * after / (1 - after)
    return carbon_to_co2((v["mass"] * before - carbon_after) * v["oxidation_pct"] / 100)


def offgas_co2(v):
    gas_pct = v["co2_pct"] + v["co_pct"]
    if gas_pct > 100:
        raise ValueError("同一股气体的二氧化碳和一氧化碳摩尔分数之和应不超过 100%。")
    return v["flow"] * v["hours"] * gas_pct * CO2_DENSITY / 1000000


def calcine_coke(v):
    carbon_in = v["raw_mass"] * v["raw_carbon_pct"] / 100
    carbon_out = (v["product"] + v["dust"]) * v["product_carbon_pct"] / 100
    return carbon_to_co2(carbon_in - carbon_out)


def ethylene_oxide(v):
    carbon_in = v["feed"] * v["feed_pct"]
    carbon_out = v["eo"] * v["eo_pct"] + v["eg"] * v["eg_pct"]
    return carbon_to_co2((carbon_in - carbon_out) / 100)


def desulfurization(v):
    return v["mass"] * v["purity_pct"] * v["factor"] * v["conversion_pct"] / 10000


OFFGAS = (
    Field("flow", "气流标况平均流量", "Nm³/h"), Field("hours", "运行时间", "h"),
    percent("co2_pct", "二氧化碳平均摩尔分数"), percent("co_pct", "一氧化碳平均摩尔分数"),
)

REFINERY = combustion() + (
    Formula("normal_flare_co2", "正常火炬单时段排放", "6.2.3.2 式（6）",
            FLARE_VOLUME + FLARE_CARBON, CO2, normal_flare_co2),
    Formula("abnormal_flare_co2", "非正常火炬单事件排放", "6.2.3.3 式（8）",
            FLARE_TIME + (Field("carbon_atoms", "气体平均每摩尔含碳原子数", "mol C/mol"),
                          percent("oxidation_pct", "燃烧效率")), CO2, abnormal_refinery_co2),
    Formula("continuous_coke", "催化剂连续烧焦（单独排放）", "6.2.4.2 式（10）", (
        Field("mass", "烧焦量", "t"), percent("carbon_pct", "焦炭含碳质量分数"),
        percent("oxidation_pct", "烧焦碳氧化率"),
    ), CO2, fuel_mass),
    Formula("batch_catalyst", "催化剂间歇再生烧焦", "6.2.4.3 式（11）", (
        Field("mass", "待再生催化剂量", "t"), percent("before_pct", "再生前含碳质量分数"),
        Field("after_pct", "再生后含碳质量分数", "%", maximum="100", exclusive_maximum=True),
        percent("oxidation_pct", "碳氧化率"),
    ), CO2, catalyst_batch),
    Formula("hydrogen_offgas", "制氢副产气直接排放", "6.2.4.5 式（12）", OFFGAS, CO2, offgas_co2),
    Formula("ethylene_decoke", "乙烯裂解炉烧焦尾气直接排放", "6.2.4.9 式（15）", OFFGAS, CO2, offgas_co2),
    Formula("petcoke_calcine", "石油焦煅烧（含除尘粉）", "6.2.4.7 式（13）", (
        Field("raw_mass", "投入生焦量", "t"), percent("raw_carbon_pct", "生焦含碳质量分数"),
        Field("product", "石油焦产品量", "t"), Field("dust", "除尘器收集的粉尘量", "t"),
        percent("product_carbon_pct", "石油焦产品含碳质量分数"),
    ), CO2, calcine_coke),
    Formula("oxidized_asphalt", "氧化沥青装置", "6.2.4.8 式（14）", (
        Field("amount", "氧化沥青产量", "t"), Field("factor", "氧化沥青排放因子", "tCO₂/t"),
    ), CO2, amount_times_factor),
    Formula("ethylene_oxide", "环氧乙烷和乙二醇装置物料平衡", "6.2.4.10 式（16）", (
        Field("feed", "乙烯投入量", "t"), percent("feed_pct", "乙烯含碳质量分数"),
        Field("eo", "环氧乙烷产量", "t"), percent("eo_pct", "环氧乙烷含碳质量分数"),
        Field("eg", "乙二醇产量", "t"), percent("eg_pct", "乙二醇含碳质量分数"),
    ), CO2, ethylene_oxide),
    feed_formula("6.2.4.11 式（17）"),
    Formula("desulfurization", "单批脱硫原料的一种碳酸盐", "6.2.4.12 式（18）", (
        Field("mass", "该批原料质量", "t"), percent("purity_pct", "该组分含量"),
        Field("factor", "纯组分完全转化的二氧化碳量", "tCO₂/t"), percent("conversion_pct", "组分转化率"),
    ), CO2, desulfurization),
) + co2_recovery("6.2.5", 19, "回收利用的") + power_heat("6.2.6", 21)


def well_test(v):
    return v["flow"] * v["hours"] * v["methane_pct"] * CH4_DENSITY / 1000000


def facility_methane(v):
    if v["count"] != v["count"].to_integral_value():
        raise ValueError("设施数量应为整数。")
    return v["count"] * v["factor"]


def facility_equivalent(v):
    return facility_methane(v) * v["gwp"]


def processing_equivalent(v):
    return amount_times_factor(v) * v["gwp"]


def sweetening(v):
    difference = v["in_vol"] * v["in_pct"] - v["out_vol"] * v["out_pct"]
    return difference * 44 * 10 / (100 * MOLAR_VOLUME)


def hydrogen_feed(v):
    return carbon_to_co2(v["volume"] * v["carbon"])


def recovered_methane(v):
    return v["volume"] * v["purity_pct"] / 100 * CH4_DENSITY * v["gwp"]


def geologic_co2(v):
    net = v["injected"] * v["injected_pct"] - v["purchased"] * v["purchased_pct"]
    return net * CO2_DENSITY / 100


FACILITIES = (
    Field("count", "该类设施数量", "个"),
    Field("factor", "该类设施适用的年甲烷排放因子", "tCH₄/(个·年)"),
)
GAS_PROCESSING = (
    Field("amount", "天然气入口处理量", "亿Nm³"),
    Field("factor", "该排放途径的甲烷因子", "tCH₄/亿Nm³"),
)

UPSTREAM = combustion() + (
    Formula("normal_flare_co2", "正常火炬二氧化碳", "6.2.3.2 式（6）",
            FLARE_VOLUME + FLARE_CARBON, CO2, normal_flare_co2),
    Formula("normal_flare_ch4", "正常火炬未燃甲烷", "6.2.3.2 式（7）",
            FLARE_VOLUME + FLARE_METHANE, CH4, normal_flare_ch4),
    Formula("abnormal_flare_co2", "非正常火炬单事件二氧化碳", "6.2.3.3 式（9）",
            FLARE_TIME + FLARE_CARBON, CO2, abnormal_upstream_co2),
    Formula("abnormal_flare_ch4", "非正常火炬单事件未燃甲烷", "6.2.3.3 式（10）",
            FLARE_TIME + FLARE_METHANE, CH4, abnormal_upstream_ch4),
    Formula("well_test_ch4", "试气作业直接放空甲烷", "6.2.4.2 式（12）", (
        Field("flow", "无阻放空标况流量", "Nm³/h"), Field("hours", "试气作业时数", "h"),
        percent("methane_pct", "放空气中甲烷摩尔分数"),
    ), CH4, well_test),
    Formula("extraction_vent", "开采设施工艺放空（整年）", "6.2.5 式（13）",
            FACILITIES + (gwp("CH₄"),), CO2E, facility_equivalent),
    Formula("extraction_leak", "开采设施设备逸散（整年）", "6.2.6 式（14）",
            FACILITIES + (gwp("CH₄"),), CO2E, facility_equivalent),
    Formula("processing_vent", "天然气处理工艺放空甲烷质量", "6.2.7.2 式（16）",
            GAS_PROCESSING, CH4, amount_times_factor),
    Formula("sweetening", "净化脱硫脱碳装置脱除二氧化碳", "6.2.7.3 式（17）", (
        Field("in_vol", "入口气体标况体积", GAS), percent("in_pct", "入口二氧化碳摩尔分数"),
        Field("out_vol", "出口气体标况体积", GAS), percent("out_pct", "出口二氧化碳摩尔分数"),
    ), CO2, sweetening),
    Formula("sulfur_hydrogen", "硫磺回收尾气加氢单元制氢", "6.2.7.4 式（18）", (
        Field("volume", "该制氢原料标况体积", GAS), Field("carbon", "制氢原料含碳量", "tC/万Nm³"),
    ), CO2, hydrogen_feed),
    Formula("processing_leak", "天然气处理逸散当量", "6.2.8 式（19）",
            GAS_PROCESSING + (gwp("CH₄"),), CO2E, processing_equivalent),
    Formula("pipeline_vent", "天然气长输储运放空（整年）", "6.2.9 式（20）",
            FACILITIES + (gwp("CH₄"),), CO2E, facility_equivalent),
    Formula("oil_pipeline_leak", "原油长输储运逸散甲烷质量", "6.2.10.2 式（22）", (
        Field("amount", "原油入口输送量", "亿t"), Field("factor", "原油输送甲烷逸散因子", "tCH₄/亿t"),
    ), CH4, amount_times_factor),
    Formula("gas_pipeline_leak", "天然气长输储运设施逸散甲烷质量（整年）", "6.2.10.3 式（23）",
            FACILITIES, CH4, facility_methane),
    Formula("recovered_ch4", "原排放方法尚未扣除的甲烷回收量", "6.2.11 式（24）", (
        Field("volume", "回收气体标况体积", GAS), percent("purity_pct", "回收气甲烷纯度"), gwp("CH₄"),
    ), CO2E, recovered_methane),
    Formula("geologic_co2", "地质封存量（扣除外购注入气）", "6.2.13 式（27）", (
        Field("injected", "注入深部储层的标况体积", GAS), percent("injected_pct", "注入气二氧化碳摩尔分数"),
        Field("purchased", "外购且用于注入的气体标况体积", GAS), percent("purchased_pct", "外购气二氧化碳摩尔分数"),
    ), CO2, geologic_co2),
    Formula("ch4_equivalent", "已核得的甲烷质量折算当量", "6.2.3.1、6.2.4.1、6.2.7.1、6.2.10.1", (
        Field("mass", "甲烷质量", CH4), gwp("CH₄"),
    ), CO2E, equivalent),
) + co2_recovery("6.2.12", 25, "回收且免排的") + power_heat("6.2.14", 28)

FORMULAS = {
    "gbt_32151_2_2015": GRID,
    "gbt_32151_10_2023": CHEMICAL,
    "gbt_32151_11_2026": COAL,
    "gbt_32151_15_2023": REFINERY,
    "gbt_32151_16_2023": UPSTREAM,
}
