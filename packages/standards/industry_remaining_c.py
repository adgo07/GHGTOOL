"""Reviewed subcalculations for GB/T 32151 parts 42–52 and 54.

Each material/device row concerns one kind and one boundary. Enterprise totals
accept already aggregated components. No emissions factor or GWP defaults.
"""
from decimal import Decimal

from .industry_formula import Field, Formula
from .industry_thermal import thermal_quantities


CO2 = "tCO₂"
CO2E = "tCO₂e"
CH4 = "tCH₄"
GAS = "万 Nm³"


def pct(key, label):
    return Field(key, label, "%", maximum="100")


def ratio(key, label):
    return Field(key, label, "比例", maximum="1")


def carbon_to_co2(carbon):
    return carbon * 44 / 12


def positive_difference(value, message):
    if value < 0:
        raise ValueError(message)
    return value


def method(key, title, eq, fields, unit, calculate):
    return Formula(key, title, f"式（{eq}）", tuple(fields), unit, calculate)


def product(key, title, eq, amount_label, unit, parameter_label, parameter_unit, result_unit):
    return method(key, title, eq,
                  [Field("amount", amount_label, unit), Field("factor", parameter_label, parameter_unit)],
                  result_unit, lambda v: v["amount"] * v["factor"])


def component_total(keys, deductions=(), *, unit=CO2, title="企业边界总量", signed=(), co2_flows=()):
    labels = {
        "fuel": "燃料燃烧", "process": "过程排放", "power_in": "购入电力", "heat_in": "购入热力",
        "power_out": "输出电力", "heat_out": "输出热力", "slag": "窑渣未反应碳",
        "refrigerant": "冷媒逸散", "flare": "火炬排放", "recovery": "甲烷回收利用",
        "waste": "废弃物处理净排放", "landfill": "填埋处理净排放",
    }
    keys = tuple(keys)
    deductions = tuple(deductions)
    fields = [Field(key, labels[key], CO2 if key in co2_flows else unit, minimum=None if key in signed else "0") for key in (*keys, *deductions)]
    return method("boundary_total", title, 1, fields, unit,
                  lambda v: sum(v[k] for k in keys) - sum(v[k] for k in deductions))


def energies(*, factor_eq=4, liquid_only=False, output_unit=CO2):
    name = "液体燃料" if liquid_only else "固体或液体燃料"
    return (
        product("fuel_heat", "单种燃料燃烧排放", 2, "燃料活动量", "GJ", "二氧化碳排放因子", "tCO₂/GJ", output_unit),
        product("mass_energy", name + "活动量", 3, name + "消耗量", "t", "低位发热量", "GJ/t", "GJ"),
        product("gas_energy", "气体燃料活动量", 3, "气体燃料消耗量", GAS, "同一标况低位发热量", "GJ/万 Nm³", "GJ"),
        method("fuel_factor", "单位热值燃烧排放因子", factor_eq,
               [Field("carbon", "单位热值含碳量", "tC/GJ"), pct("oxidation", "碳氧化率")],
               "tCO₂/GJ", lambda v: carbon_to_co2(v["carbon"] * v["oxidation"] / 100)),
    )


def transfers(power_in, heat_in, power_out=None, heat_out=None, *, output_unit=CO2):
    result = []
    for key, title, eq, unit in (
        ("power_in", "购入电力", power_in, "MWh"), ("heat_in", "购入热力", heat_in, "GJ"),
        ("power_out", "输出电力", power_out, "MWh"), ("heat_out", "输出热力", heat_out, "GJ"),
    ):
        if eq is not None:
            result.append(product(key, title + "对应排放", eq, title + "活动量", unit,
                                  "适用排放因子", "tCO₂/" + unit, output_unit))
    return tuple(result)


def heat_quantities(water_eq, steam_eq):
    return thermal_quantities(f"热水式（{water_eq}），蒸汽式（{steam_eq}）")


def carbonate(eq):
    return method("carbonate", "反应消耗的碳酸盐排放", eq,
                  [Field("mass", "该种碳酸盐物料消耗量", "t"), pct("purity", "碳酸盐纯度"),
                   Field("factor", "纯碳酸盐排放因子", "tCO₂/t")], CO2,
                  lambda v: v["mass"] * v["purity"] * v["factor"] / 100)


def two_sources(key, title, eq, first, second):
    return method(key, title, eq, [Field("first", first, CO2), Field("second", second, CO2)],
                  CO2, lambda v: v["first"] + v["second"])


GROSS = ("fuel", "process", "power_in", "heat_in")
EXPORTS = ("power_out", "heat_out")
CO2_ENERGY_FLOWS = ("fuel", "power_in", "heat_in", *EXPORTS)


def process_boundaries(part):
    """The annex E rows describe overlapping boundaries and never post to enterprise totals."""
    labels = {
        "fuel": "本工序燃料燃烧", "process": "本工序过程排放", "power_in": "本工序购入电力",
        "heat_in": "本工序购入热力", "heat_flow": "本工序热力（购入为正，烟气余热输出为负）",
        "power_out": "本工序输出电力", "heat_out": "本工序输出热力", "slag": "本工序窑渣未反应碳",
        "blister": "铜精矿至粗铜工序合计", "refining": "粗铜至阳极铜工序合计",
        "lead_bullion": "粗铅工序合计", "lead_refining": "铅电解精炼工序合计",
        "pretreatment": "废电池预处理工序合计", "paste": "铅膏冶炼工序合计",
        "grid": "铅栅冶炼工序合计", "fire": "再生铅火法精炼工序合计",
        "electrolysis": "再生铅电解精炼工序合计", "crude": "粗锌锭工序合计",
        "distillation": "粗锌精馏工序合计", "oxide": "富集氧化锌工序合计",
        "calcine": "富集氧化锌至焙砂工序合计", "enrichment": "含锌二次资源火法富集工序合计",
        "zinc_route": "选定湿法或火法炼锌工序合计",
    }
    def stage(eq, title, additions, deductions=(), *, summed_stages=False):
        fields = tuple(Field(k, labels[k], CO2, minimum=None if summed_stages or k == "heat_flow" else "0")
                       for k in (*additions, *deductions))
        return Formula(f"stage_{eq}", title, f"附录 E 式（E.{eq}）", fields, CO2,
                       lambda v: sum(v[k] for k in additions) - sum(v[k] for k in deductions))

    fuel_electricity = ("fuel", "power_in")
    fuel_process_electricity = ("fuel", "process", "power_in")
    if part == 42:
        return (
            stage(1, "铜精矿至粗铜", fuel_process_electricity, ("heat_out",)),
            stage(2, "粗铜至阳极铜精炼", (*fuel_electricity, "heat_flow")),
            stage(3, "铜精矿至阳极铜合计", ("blister", "refining"), summed_stages=True),
            stage(4, "精矿路线阴极铜工序", (*fuel_electricity, "heat_in")),
            stage(5, "粗杂铜至阳极铜", (*fuel_process_electricity, "heat_flow")),
            stage(6, "粗杂铜路线阴极铜工序", (*fuel_electricity, "heat_in")),
        )
    if part == 43:
        return (
            stage(1, "矿产粗铅工序", GROSS, ("heat_out",)),
            stage(2, "矿产铅电解精炼工序", GROSS),
            stage(3, "矿产铅冶炼工艺合计", ("lead_bullion", "lead_refining"), summed_stages=True),
            stage(4, "矿产铅氧化锌回收", GROSS, ("heat_out",)),
            stage(5, "废铅蓄电池预处理", ("power_in",)),
            stage(6, "废电池铅膏冶炼", GROSS, ("heat_out",)),
            stage(7, "废电池铅栅冶炼", fuel_electricity),
            stage(8, "再生铅火法精炼", fuel_electricity),
            stage(9, "再生铅电解精炼", GROSS),
            stage(10, "废铅蓄电池至再生铅合计",
                  ("pretreatment", "paste", "grid", "fire", "electrolysis"), summed_stages=True),
            stage(11, "金属态铅废料至再生铅", fuel_electricity),
        )
    return (
        stage(1, "湿法电锌锌锭工序", GROSS, (*EXPORTS, "slag")),
        stage(2, "火法粗锌锭工序", fuel_process_electricity, (*EXPORTS, "slag")),
        stage(3, "火法粗锌精馏工序", fuel_electricity),
        stage(4, "火法精馏锌锭工序合计", ("crude", "distillation"), summed_stages=True),
        stage(5, "二次资源至富集氧化锌", fuel_process_electricity, (*EXPORTS, "slag")),
        stage(6, "富集氧化锌至富集锌焙砂", GROSS),
        stage(7, "二次资源至富集锌焙砂合计", ("oxide", "calcine"), summed_stages=True),
        stage(8, "含锌二次资源炼锌工序合计", ("enrichment", "zinc_route"), summed_stages=True),
    )


def smelting(part):
    raw = "冶金还原剂或原料" if part == 42 else "冶金还原剂"
    deductions = EXPORTS + (("slag",) if part == 44 else ())
    result = [
        component_total(GROSS, deductions),
        *energies(),
        two_sources("process_sum", "生产过程小计", 5, "碳酸盐反应排放", "原料用途排放"),
        carbonate(6),
        product("material_mass", "固液原料用途排放", 7, raw + "消费量", "t", "原料用途排放因子", "tCO₂/t", CO2),
        product("material_gas", "气体原料用途排放", 7, raw + "消费量", GAS, "原料用途排放因子", "tCO₂/万 Nm³", CO2),
        *transfers(8, 9, 10, 11), *heat_quantities(12, 13),
    ]
    if part == 44:
        result.append(method("slag_carbon", "窑渣未完全反应碳的扣减量", 14,
                             [Field("mass", "窑渣质量", "t"), pct("carbon", "窑渣含碳百分数")], CO2,
                             lambda v: carbon_to_co2(v["mass"] * v["carbon"] / 100)))
    return (*result, *process_boundaries(part))


PHOSPHATE = (
    component_total(GROSS, EXPORTS, title="各单元合计（单元内或企业汇总）"),
    *energies(), two_sources("process_sum", "核算单元过程小计", 5, "磷矿石分解排放", "其他碳酸盐排放"),
    product("ore", "磷矿石分解排放", 6, "该批磷矿石消耗量", "t", "矿石排放因子", "tCO₂/t", CO2),
    carbonate(7), *transfers(8, 9, 10, 11), *heat_quantities(12, 13),
)
BATTERY = (
    component_total(GROSS, ("heat_out",), title="各单元合计（单元内或企业汇总）"),
    *energies(), two_sources("process_sum", "核算单元过程小计", 5, "碳酸盐排放", "有机物裂解排放"),
    carbonate(6), product("pyrolysis", "残存有机物裂解排放", 7, "实际热解的残存有机物量", "t", "裂解排放因子", "tCO₂/t", CO2),
    *transfers(8, 9, heat_out=10), *heat_quantities(11, 12),
)
FIBER = (
    component_total(GROSS, EXPORTS, unit=CO2E), *energies(output_unit=CO2E),
    method("carbonate_molar", "反应碳酸盐分解排放", 5,
           [Field("mass", "释放二氧化碳的物料消耗量", "t"), pct("purity", "碳酸盐纯度"),
            Field("molar_mass", "碳酸盐相对分子质量", "1", exclusive_minimum=True)], CO2E,
           lambda v: v["mass"] * v["purity"] * 44 / (100 * v["molar_mass"])),
    *transfers(6, 7, 8, 9, output_unit=CO2E), *heat_quantities(10, 11),
)

METHANE_GWP = Field("gwp", "甲烷全球变暖潜势", "tCO₂e/tCH₄", exclusive_minimum=True)


def gas_release(key, title, eq, unit):
    parameter_unit = f"tCH₄/({unit}·年)" if eq in (9, 10, 11) else "tCH₄/t"
    return method(key, title, eq,
                  [Field("amount", "该类设施年度管长、数量或供应量", unit), Field("factor", "对应甲烷排放因子", parameter_unit), METHANE_GWP],
                  CO2E, lambda v: v["amount"] * v["factor"] * v["gwp"])


def flare_component(v):
    if v["atoms"] != v["atoms"].to_integral_value():
        raise ValueError("分子中碳原子数必须是正整数。")
    return 12 * v["atoms"] * (v["fraction"] / 100) * 10 / Decimal("22.4")


# Appendix D reports volume under the standard's reference state. Its rows
# produce tCH4 or Nm³, never tCO2e enterprise postings.
STANDARD_PRESSURE_PA = Decimal("101325")
STANDARD_TEMPERATURE_K = Decimal("273.15")
PI = Decimal("3.1415926535897932384626433832795028841971693993751")


def standard_pipe_volume(v, pressure_over_z):
    section = PI * v["diameter"] * v["diameter"] / 4
    return (section * v["length"] * pressure_over_z * v["reference_z"] * STANDARD_TEMPERATURE_K
            / (STANDARD_PRESSURE_PA * v["temperature"]))


def depressurised_methane(v):
    if v["after_pressure"] > v["before_pressure"]:
        raise ValueError("降压作业的终点绝压不能高于起点绝压。")
    difference = positive_difference(v["before_pressure"] / v["before_z"] - v["after_pressure"] / v["after_z"],
                                     "请核对降压前后绝压和压缩因子。")
    return standard_pipe_volume(v, difference) * v["ch4"] * Decimal("0.000717")


PIPE_GEOMETRY = (
    Field("diameter", "管道公称直径", "m", exclusive_minimum=True),
    Field("length", "本次作业管段长度", "m"),
    Field("temperature", "管段作业温度", "K", exclusive_minimum=True),
    Field("reference_z", "标准状况压缩因子", "1", exclusive_minimum=True),
)
PURGE_STATE = (
    Field("pressure", "置换前绝对压力", "Pa", exclusive_minimum=True),
    Field("z", "作业气体压缩因子", "1", exclusive_minimum=True),
)


def displacement(v):
    return standard_pipe_volume(v, v["pressure"] / v["z"])


def volume_to_methane(v):
    return v["volume"] * v["ch4"] * Decimal("0.000717")


NORMAL_OPERATIONS = (
    Formula("pressure_reduction", "单次降压作业放散甲烷", "附录 D 式（D.1）",
            (*PIPE_GEOMETRY, Field("before_pressure", "降压前绝对压力", "Pa", exclusive_minimum=True),
             Field("after_pressure", "降压后绝对压力", "Pa", exclusive_minimum=True),
             Field("before_z", "降压前压缩因子", "1", exclusive_minimum=True),
             Field("after_z", "降压后压缩因子", "1", exclusive_minimum=True), ratio("ch4", "甲烷体积分数")),
            CH4, depressurised_methane),
    Formula("purge_gas_in", "燃气置换空气或惰性气体的放散量", "附录 D.2 式（D.3）及其前文推荐系数",
            (*PIPE_GEOMETRY, *PURGE_STATE), "Nm³", lambda v: displacement(v) / 2),
    Formula("purge_gas_out", "空气或惰性气体置换燃气的放散量", "附录 D.2 式（D.3）及其前文推荐系数",
            (*PIPE_GEOMETRY, *PURGE_STATE), "Nm³", displacement),
    Formula("purge_methane", "单次置换对应甲烷", "附录 D 式（D.2）",
            (Field("volume", "已确认的置换放散量", "Nm³"), ratio("ch4", "甲烷体积分数")), CH4, volume_to_methane),
    Formula("event_methane", "已知事件放空量对应甲烷", "附录 D 式（D.4）",
            (Field("volume", "事件放空标况气量", "Nm³"), ratio("ch4", "甲烷体积分数")), CH4, volume_to_methane),
)


TOWN_GAS = (
    component_total(("fuel", "flare", "process", "power_in", "heat_in"), ("recovery", *EXPORTS), unit=CO2E, co2_flows=CO2_ENERGY_FLOWS),
    *energies(),
    method("flare_total", "火炬温室气体小计", 5,
           [Field("co2", "火炬二氧化碳", CO2), Field("methane", "火炬甲烷", CH4), METHANE_GWP],
           CO2E, lambda v: v["co2"] + v["methane"] * v["gwp"]),
    method("flare_co2", "火炬二氧化碳排放", 6,
           [Field("volume", "该火炬气体体积", GAS), Field("carbon", "除二氧化碳外的总含碳量", "tC/万 Nm³"),
            pct("efficiency", "燃烧效率"), pct("co2", "原气二氧化碳体积分数")], CO2,
           lambda v: v["volume"] * (carbon_to_co2(v["carbon"] * v["efficiency"] / 100)
                                     + v["co2"] * Decimal("19.77") / 100)),
    method("flare_ch4", "火炬未销毁甲烷", 7,
           [Field("volume", "该火炬气体体积", GAS), pct("ch4", "甲烷体积分数"), pct("efficiency", "燃烧效率")],
           CH4, lambda v: v["volume"] * v["ch4"] * (100 - v["efficiency"]) * Decimal("7.17") / 10000),
    method("flare_carbon", "火炬气中单个非二氧化碳组分的含碳量", 8,
           [Field("atoms", "每分子碳原子数", "个", exclusive_minimum=True), pct("fraction", "该组分体积分数")],
           "tC/万 Nm³", flare_component),
    gas_release("pipe_length", "按长度的市政或庭院管道逸散", 9, "km"),
    gas_release("pipe_count", "按条数的庭院管道逸散", 9, "条"),
    gas_release("regulator", "调压设施逸散", 9, "座"),
    gas_release("pipe_vent", "管道常规放空", 10, "km"),
    gas_release("regulator_vent", "调压设施检维修和启停放空", 10, "座"),
    gas_release("event_vent", "管道事件放空", 11, "km"),
    gas_release("cng", "压缩天然气供应过程", 12, "t"), gas_release("lng", "液化天然气供应过程", 13, "t"),
    method("recovery", "甲烷回收利用扣减量", 14,
           [Field("volume", "回收气体体积", GAS), pct("ch4", "甲烷体积分数"), METHANE_GWP],
           CO2E, lambda v: v["volume"] * v["ch4"] * Decimal("7.17") * v["gwp"] / 100),
    *transfers(15, 17, 16, 18), *heat_quantities(19, 20), *NORMAL_OPERATIONS,
)

def landfill_methane(v):
    remaining = positive_difference(
        v["generated"] - v["flared"] - v["power"] - v["heat"] - v["purified"],
        "本年甲烷各去向合计超过产生量，请核对同一边界和单位。",
    )
    return remaining * (1 - v["oxidation"]) * v["gwp"]


def current_landfill_methane(v):
    # Only the current W_t term of eq. 6. Historical W_x terms need
    # the confirmed interpretation of DOC_x (GHG-STD-32151-49-001).
    months = 6 - v["delay"]
    if months < 0:
        raise ValueError("延迟超过六个月时，式（6）本年项的时间系数需另外核实。")
    fraction = 1 - (-months * v["k"] / 12).exp()
    return (v["landfilled"] * v["doc"] * v["decomposable"] * v["correction"]
            * fraction * v["methane"] / 100 * 16 / 12)


LANDFILL = (
    component_total(("fuel", "landfill", "power_in", "heat_in"), EXPORTS, unit=CO2E, co2_flows=CO2_ENERGY_FLOWS), *energies(),
    method("landfill_methane", "填埋处理过程净排放", 5,
           [Field("generated", "已确认的本年甲烷产生量", CH4), Field("flared", "火炬销毁甲烷", CH4),
            Field("power", "用于发电的甲烷", CH4), Field("heat", "用于供热销毁的甲烷", CH4),
            Field("purified", "用于提纯的甲烷", CH4), ratio("oxidation", "覆盖层氧化因子"), METHANE_GWP], CO2E, landfill_methane),
    method("current_landfill_generation", "仅本年入场垃圾对本年甲烷产生量的贡献", 6,
           [Field("landfilled", "本年入场填埋量", "t"), Field("doc", "本年可降解有机碳含量", "tC/t", maximum="1"),
            ratio("decomposable", "可分解的可降解有机碳比例"), ratio("correction", "本年甲烷修正因子"),
            Field("delay", "厌氧分解延迟时间", "月"), Field("k", "甲烷产生率", "1/年"),
            pct("methane", "填埋气甲烷体积分数")], CH4, current_landfill_methane),
    method("flared_methane", "火炬销毁甲烷量", 7,
           [Field("mass", "火炬管路甲烷质量", "kg"), pct("efficiency", "火炬效率")], CH4,
           lambda v: v["mass"] * v["efficiency"] / 100000),
    method("power_methane", "用于发电的甲烷量", 8, [Field("mass", "发电管路甲烷质量", "kg")],
           CH4, lambda v: v["mass"] / 1000),
    method("heat_methane", "供热销毁甲烷量", 9,
           [Field("mass", "供热管路甲烷质量", "kg"), ratio("destroyed", "设备销毁甲烷比例")], CH4,
           lambda v: v["mass"] * v["destroyed"] / 1000),
    method("purified_methane", "用于提纯的甲烷量", 10, [Field("mass", "提纯管路甲烷质量", "kg")],
           CH4, lambda v: v["mass"] / 1000),
    method("methane_mass", "管路填埋气折年甲烷质量", 11,
           [Field("volume", "标准状况年填埋气量", "m³/年"), pct("ch4", "甲烷体积分数")], "kgCH₄/年",
           lambda v: v["volume"] * v["ch4"] * Decimal("0.717") / 100),
    method("doc_component", "单类废弃物对混合 DOC 的贡献", 12,
           [pct("doc", "该类废弃物可降解有机碳比例"), pct("share", "该类废弃物质量占比")], "tC/t",
           lambda v: v["doc"] * v["share"] / 10000),
    method("decay_rate", "半衰期折年甲烷产生率", 13, [Field("half_life", "半衰期", "年", exclusive_minimum=True)],
           "1/年", lambda v: Decimal(2).ln() / v["half_life"]),
    *transfers(14, 16, 15, 17), *heat_quantities(18, 19),
)


def refrigerant(v):
    leaked = positive_difference(v["added"] - v["recovered"], "回收量大于本期该冷媒补充量，请核对边界。")
    return leaked * v["gwp"]


COLD_STORE = (
    component_total(("fuel", "refrigerant", "power_in", "heat_in"), EXPORTS, unit=CO2E, co2_flows=CO2_ENERGY_FLOWS), *energies(),
    method("refrigerant", "单种冷媒逸散排放", 5,
           [Field("added", "本期补充量（剔除新建初次充注）", "t"), Field("recovered", "本期回收量", "t"),
            Field("gwp", "该冷媒全球变暖潜势", "tCO₂e/t", exclusive_minimum=True)], CO2E, refrigerant),
    *transfers(6, 8, 7, 9), *heat_quantities(10, 11),
)

STAMPING = (
    component_total(("fuel", "power_in", "heat_in")), *energies(), *transfers(5, 6),
    method("purchased_heat_sum", "购入热水与蒸汽热量之和", 7,
           [Field("water", "购入热水热量", "GJ"), Field("steam", "购入蒸汽热量", "GJ")],
           "GJ", lambda v: v["water"] + v["steam"]),
    *heat_quantities(8, 9),
)


def inventory(unit, key, title):
    return method(key, title, 4,
                  [Field("purchases", "报告期购入", unit), Field("opening", "期初库存", unit),
                   Field("closing", "期末库存", unit)], unit,
                  lambda v: positive_difference(v["opening"] + v["purchases"] - v["closing"], "期末库存超过期初和购入量之和。"))


CERAMICS = (
    component_total(GROSS), *energies(factor_eq=5, liquid_only=True),
    inventory("t", "liquid_inventory", "液体燃料实际消耗量"), inventory(GAS, "gas_inventory", "气体燃料实际消耗量"),
    method("kiln_carbonate", "入窑坯体和装饰材料排放", 6,
           [Field("mass", "全期入窑坯体及装饰材料质量", "t"), pct("carbonate", "材料中碳酸根质量分数")], CO2,
           lambda v: v["mass"] * v["carbonate"] * 44 / 6000),
    *transfers(8, 9),
)


def sulfur_fuel(key, title, unit, lhv_unit):
    return method(key, title, 2,
                  [Field("amount", "消耗量", unit), Field("lhv", "同计量基准低位发热量", lhv_unit),
                   Field("carbon", "单位热值含碳量", "tC/GJ"), pct("oxidation", "碳氧化率")], CO2,
                  lambda v: carbon_to_co2(v["amount"] * v["lhv"] * v["carbon"] * v["oxidation"] / 100))


SULFURIC_ACID = (
    # 6.2.6.2 requires zero output emissions for waste-heat power and steam.
    # Do not ask for or credit purchased-energy factors against that output.
    component_total(("fuel", "process", "waste", "power_in", "heat_in"), signed=("waste",)),
    sulfur_fuel("mass_fuel", "固液燃料燃烧", "t", "GJ/t"), sulfur_fuel("gas_fuel", "气体燃料燃烧", GAS, "GJ/万 Nm³"),
    method("carbon_feed", "含碳原辅料过程排放", 3,
           [Field("mass", "投入质量", "t"), Field("carbon", "原辅料含碳量", "tC/t", maximum="1")],
           CO2, lambda v: carbon_to_co2(v["mass"] * v["carbon"])),
    carbonate(4),
    method("sludge_carbon", "输出污泥带出碳的扣减量", 4,
           [Field("mass", "污泥输出质量", "t"), Field("carbon", "污泥含碳量", "tC/t", maximum="1")],
           CO2, lambda v: carbon_to_co2(v["mass"] * v["carbon"])),
    method("waste_net", "废弃物处理处置净排放", 4,
           [Field("carbonate", "各类反应碳酸盐合计排放", CO2), Field("sludge", "污泥带出碳的扣减量", CO2)],
           CO2, lambda v: v["carbonate"] - v["sludge"]),
    *transfers(5, 6), *heat_quantities(8, 7),
)

FORMULAS = {
    "gbt_32151_42_2024": smelting(42),
    "gbt_32151_43_2024": smelting(43),
    "gbt_32151_44_2024": smelting(44),
    "gbt_32151_45_2024": PHOSPHATE,
    "gbt_32151_46_2024": BATTERY,
    "gbt_32151_47_2024": FIBER,
    "gbt_32151_48_2026": TOWN_GAS,
    "gbt_32151_49_2026": LANDFILL,
    "gbt_32151_50_2025": COLD_STORE,
    "gbt_32151_51_2025": STAMPING,
    "gbt_32151_52_2025": CERAMICS,
    "gbt_32151_54_2025": SULFURIC_ACID,
}
