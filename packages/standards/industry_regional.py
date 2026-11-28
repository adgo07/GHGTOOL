"""Formulae for GB/T 32151 parts 21, 22, 23, 25 and 27 (2024).

Values represent one material, animal, crop, management path or fuel unless
explicitly labelled otherwise. Output-energy and capture lines are positive
deduction magnitudes. No default emissions factors are supplied by this module.
"""
from decimal import Decimal

from packages.standards.industry_formula import Field, Formula
from packages.standards.industry_thermal import thermal_quantities


def percent(key: str, label: str) -> Field:
    return Field(key, label, "%", maximum="100")


def gwp(gas: str) -> Field:
    return Field("gwp", f"{gas} 全球变暖潜势", f"tCO₂e/t{gas}", exclusive_minimum=True)


def nonnegative(value: Decimal, message: str) -> Decimal:
    if value < 0:
        raise ValueError(message)
    return value


def energy_and_factor(values):
    return values["energy"] * values["factor"]


def energy_operations(fuel_equation: int, heat_value_equation: int, carbon_equation: int,
                      purchase_equation: int) -> tuple[Formula, ...]:
    operations = [
        Formula("fuel_energy", "单种燃料燃烧排放量", f"式（{fuel_equation}）",
                (Field("energy", "化石部分的燃料活动量", "GJ"),
                 Field("factor", "该燃料的二氧化碳排放因子", "tCO₂/GJ")),
                "tCO₂", energy_and_factor),
        Formula("solid_liquid_fuel_energy", "固体或液体燃料活动量", f"式（{heat_value_equation}）",
                (Field("mass", "化石部分的燃料净用量", "t"),
                 Field("lhv", "平均低位发热量", "GJ/t")),
                "GJ", lambda v: v["mass"] * v["lhv"]),
        Formula("gaseous_fuel_energy", "气体燃料活动量", f"式（{heat_value_equation}）",
                (Field("volume", "化石气体净用量（标准状态）", "万 m³"),
                 Field("lhv", "同一标准状态的低位发热量", "GJ/万 m³")),
                "GJ", lambda v: v["volume"] * v["lhv"]),
        Formula("fuel_carbon_factor", "由单位热值含碳量计算燃烧因子", f"式（{carbon_equation}）",
                (Field("carbon", "单位热值含碳量", "tC/GJ"), percent("oxidation", "碳氧化率")),
                "tCO₂/GJ", lambda v: v["carbon"] * v["oxidation"] * 44 / 1200),
    ]
    for i, (key, title, label, unit) in enumerate((
        ("purchased_power", "购入电力排放量", "购入电量", "MWh"),
        ("purchased_heat", "购入热力排放量", "购入热量", "GJ"),
        ("exported_power", "输出电力扣减量", "输出电量", "MWh"),
        ("exported_heat", "输出热力扣减量", "输出热量", "GJ"),
    )):
        operations.append(Formula(key, title, f"式（{purchase_equation + i}）",
                                  (Field("energy", label, unit),
                                   Field("factor", "该项适用的排放因子", f"tCO₂/{unit}")),
                                  "tCO₂", energy_and_factor))
    return tuple(operations)


def casting_auxiliary_use(v):
    net = v["purchased"] + v["opening"] - v["closing"] - v["other"] - v["sold"]
    return nonnegative(net, "本期辅料净消耗量为负，请核对库存、外销和其他用途是否属于同一批次。")


FOUNDRY = energy_operations(2, 3, 4, 9) + (
    Formula("casting_raw", "黑色金属熔炼含碳原料排放量", "6.2.3.1.2 式（6）",
            (Field("mass", "该含碳原料净消耗量", "t"), Field("factor", "该原料排放因子", "tCO₂/t")),
            "tCO₂", lambda v: v["mass"] * v["factor"]),
    Formula("casting_auxiliary", "浇注含碳辅料排放量", "6.2.3.1.3 式（7）",
            (Field("mass", "该种浇注辅料净消耗量", "t"), Field("factor", "该辅料排放因子", "tCO₂/t")),
            "tCO₂", lambda v: v["mass"] * v["factor"]),
    Formula("casting_auxiliary_use", "浇注辅料净消耗量", "6.2.3.2 式（8）",
            (Field("purchased", "购入量", "t"), Field("opening", "期初库存", "t"),
             Field("closing", "期末库存", "t"), Field("other", "铸造生产以外的消耗", "t"),
             Field("sold", "外销量", "t")), "t", casting_auxiliary_use),
    Formula("casting_output", "按销售和库存折算铸件产量", "6.2.5.2 式（14）",
            (Field("sold", "该种铸件销售量", "t"), Field("opening", "该种铸件期初库存", "t"),
             Field("closing", "该种铸件期末库存", "t")),
            "t", lambda v: nonnegative(v["sold"] + v["closing"] - v["opening"],
                                      "本期铸件产量为负，请核对销售量与期初、期末库存。")),
    Formula("casting_retained", "铸件固碳扣减量", "6.2.5.1 式（13）",
            (Field("production", "该种固碳铸件产量", "t"), Field("factor", "该铸件固碳因子", "tCO₂/t")),
            "tCO₂", lambda v: v["production"] * v["factor"]),
    Formula("casting_product_factor", "由铸件含碳量求固碳因子", "6.2.5.3",
            (percent("carbon_pct", "铸件含碳质量百分比"),),
            "tCO₂/t", lambda v: v["carbon_pct"] * 44 / 1200),
)


def methane_per_head(v):
    return v["stock"] * v["factor"] * v["gwp"] / 1000


def recovered_biogas(v):
    # 0.67 tCH4/(1000 m³ CH4) at the state specified in 5.2.6.
    return v["volume"] * v["methane_pct"] / 100 * Decimal("0.67") * v["gwp"]


def indirect_manure_factor(v):
    nitrogen_loss = (v["volatilized"] * v["gas_factor"] + v["leached"] * v["leach_factor"]) / 100
    return v["nitrogen"] * v["share"] / 100 * nitrogen_loss * 44 / 28


STOCK = Field("stock", "该类动物年平均存栏", "年头或年只")
METHANE_HEAD = Field("factor", "该气体来源的年头因子", "kgCH₄/(年·头或只)")
N_EXCRETION = Field("nitrogen", "每年头粪尿氮排泄量", "kgN/(年·头或只)")
SHARE = percent("share", "该管理方式分配到的粪便比例")
BIOGAS_FIELDS = (Field("volume", "该去向沼气体积（本标准状态）", "千标 m³"),
                 percent("methane_pct", "甲烷体积分数"), gwp("CH₄"))
LIVESTOCK = energy_operations(2, 3, 4, 18) + (
    Formula("short_stock", "短生长期动物折算年平均存栏", "5.2.3.2 式（6）",
            (Field("animals", "该批饲养量", "头或只"),
             Field("days", "生长天数（不足一年）", "d", maximum="365", exclusive_maximum=True)),
            "年头或年只", lambda v: v["animals"] * v["days"] / 365),
    Formula("enteric", "单类畜种肠道发酵甲烷排放", "5.2.3 式（5）",
            (STOCK, METHANE_HEAD, gwp("CH₄")), "tCO₂e", methane_per_head),
    Formula("feed_energy", "反刍动物按干物质采食量计算日摄取总能", "5.2.3.3.3 式（8）",
            (Field("dry_matter", "每日干物质采食量", "kg/(d·头或只)"),), "MJ/(d·头或只)",
            lambda v: v["dry_matter"] * Decimal("18.45")),
    Formula("enteric_factor", "反刍动物按采食能量计算肠道因子", "5.2.3.3.3 式（7）",
            (Field("gross_energy", "日均摄取总能量", "MJ/(d·头)"), percent("methane_pct", "转化为甲烷能的比例")),
            "kgCH₄/(年·头)", lambda v: v["gross_energy"] * v["methane_pct"] * 365 / 100 / Decimal("55.65")),
    Formula("manure_ch4", "单类畜禽粪便管理甲烷排放", "5.2.4 式（9）",
            (STOCK, METHANE_HEAD, gwp("CH₄")), "tCO₂e", methane_per_head),
    Formula("manure_ch4_route", "单一管理方式对粪便甲烷年头因子的贡献", "5.2.4.3.2 式（10）",
            (Field("vs", "每日排出挥发性固体", "kgVS/(d·头或只)"),
             Field("capacity", "最大产甲烷能力", "m³CH₄/kgVS"), percent("conversion", "该方式的甲烷转化率"), SHARE),
            "kgCH₄/(年·头或只)",
            lambda v: v["vs"] * 365 * v["capacity"] * Decimal("0.67") * v["conversion"] * v["share"] / 10000),
    Formula("manure_n2o", "单类畜禽粪便管理氧化亚氮排放", "5.2.5 式（11）",
            (STOCK, Field("direct", "直接排放年头因子", "kgN₂O/(年·头或只)"),
             Field("indirect", "间接排放年头因子", "kgN₂O/(年·头或只)"), gwp("N₂O")),
            "tCO₂e", lambda v: v["stock"] * (v["direct"] + v["indirect"]) * v["gwp"] / 1000),
    Formula("manure_n2o_direct_route", "单一管理方式对直接氧化亚氮年头因子的贡献", "5.2.5.3.2 式（12）",
            (N_EXCRETION, SHARE, Field("factor", "该方式的直接氮转化因子", "kgN₂O-N/kgN")),
            "kgN₂O/(年·头或只)", lambda v: v["nitrogen"] * v["share"] * v["factor"] * 44 / 2800),
    Formula("manure_n2o_indirect_route", "单一管理方式对间接氧化亚氮年头因子的贡献", "5.2.5.3.2 式（13）",
            (N_EXCRETION, SHARE, percent("volatilized", "挥发氮损失比例"),
             Field("gas_factor", "挥发氮沉降转化因子", "kgN₂O-N/kgN"), percent("leached", "淋溶径流损失比例"),
             Field("leach_factor", "淋溶径流转化因子", "kgN₂O-N/kgN")),
            "kgN₂O/(年·头或只)", indirect_manure_factor),
    Formula("biogas_self", "沼气回收自用扣减量", "5.2.6.1 式（15）", BIOGAS_FIELDS, "tCO₂e", recovered_biogas),
    Formula("biogas_supplied", "沼气回收外供扣减量", "5.2.6.1 式（16）", BIOGAS_FIELDS, "tCO₂e", recovered_biogas),
)


def residue_n(v):
    residue = v["yield_t"] * (100 - v["harvest_index"]) / v["harvest_index"]
    return residue * v["nitrogen_pct"] / 100 * (v["return_pct"] / 100 + v["root_shoot"])


FERTILIZER_FIELDS = (Field("mass", "该种肥料施用量", "t"), percent("nitrogen_pct", "产品含氮质量百分比"))
N_APPLIED = Field("nitrogen", "折纯施氮量", "tN")
CROPS = energy_operations(2, 3, 4, 13) + (
    Formula("rice_ch4", "单类稻田甲烷排放", "5.2.3.1 式（5）",
            (Field("area", "该稻作类型种植面积", "hm²"), Field("factor", "对应稻作类型的甲烷因子", "kgCH₄/hm²"), gwp("CH₄")),
            "tCO₂e", lambda v: v["area"] * v["factor"] * v["gwp"] / 1000),
    Formula("mineral_n", "化肥折纯施氮量", "5.2.4.2 式（10）", FERTILIZER_FIELDS,
            "tN", lambda v: v["mass"] * v["nitrogen_pct"] / 100),
    Formula("organic_n", "有机肥折纯施氮量", "5.2.4.2 式（11）", FERTILIZER_FIELDS,
            "tN", lambda v: v["mass"] * v["nitrogen_pct"] / 100),
    Formula("residue_n", "单种作物秸秆和根系还田氮", "5.2.4.2 式（12）",
            (Field("yield_t", "作物经济产量", "t"),
             Field("harvest_index", "收获指数", "%", maximum="100", exclusive_minimum=True),
             percent("nitrogen_pct", "秸秆及根系含氮质量百分比"), percent("return_pct", "地上秸秆还田比例"),
             Field("root_shoot", "根冠比", "比值")), "tN", residue_n),
    Formula("field_n2o_direct", "施肥直接氧化亚氮质量", "5.2.4.1 式（7）",
            (N_APPLIED, Field("factor", "直接氮转化因子", "tN₂O-N/tN")),
            "tN₂O", lambda v: v["nitrogen"] * v["factor"] * 44 / 28),
    Formula("field_n2o_volatilization", "挥发沉降间接氧化亚氮质量", "5.2.4.1 式（8）",
            (N_APPLIED, percent("loss", "该肥种挥发损失比例"), Field("factor", "沉降氮转化因子", "tN₂O-N/tN")),
            "tN₂O", lambda v: v["nitrogen"] * v["loss"] * v["factor"] * 44 / 2800),
    Formula("field_n2o_leaching", "淋溶径流间接氧化亚氮质量", "5.2.4.1 式（9）",
            (N_APPLIED, percent("loss", "淋溶径流损失比例"), Field("factor", "淋溶径流氮转化因子", "tN₂O-N/tN")),
            "tN₂O", lambda v: v["nitrogen"] * v["loss"] * v["factor"] * 44 / 2800),
    Formula("field_n2o_equivalent", "农田施肥氧化亚氮排放当量", "5.2.4.1 式（6）",
            (Field("direct", "直接排放量", "tN₂O"), Field("volatilization", "挥发沉降排放量", "tN₂O"),
             Field("leaching", "淋溶径流排放量", "tN₂O"), gwp("N₂O")),
            "tCO₂e", lambda v: (v["direct"] + v["volatilization"] + v["leaching"]) * v["gwp"]),
)


def cod_removed(v):
    difference = nonnegative(v["inlet"] - v["outlet"], "出口浓度高于进口，请核对同一厌氧系统的浓度与时段。")
    return v["volume"] * difference


def wastewater_ch4(v):
    net_cod = nonnegative(v["cod"] - v["sludge"], "污泥带走的有机物超过总去除量，请核对 COD 口径。")
    remaining = nonnegative(net_cod * v["factor"] - v["recovered"], "回收量超过该批废水的产甲烷量，请核对处理边界和报告期。")
    return remaining * v["gwp"] / 1000


FOOD = energy_operations(2, 3, 4, 10) + thermal_quantities("5.2.5.2 式（14）（15）") + (
    Formula("carbonates", "单种碳酸盐消耗排放", "5.2.3.1 式（5）",
            (Field("mass", "该碳酸盐物料消耗量", "t"), percent("purity", "碳酸盐纯度"),
             Field("factor", "纯碳酸盐排放因子", "tCO₂/t")), "tCO₂",
            lambda v: v["mass"] * v["purity"] * v["factor"] / 100),
    Formula("industrial_co2_loss", "外购工业二氧化碳原料损耗", "5.2.3.1 式（5）",
            (Field("consumed", "外购工业 CO₂ 用量（剔除空气分离和生物发酵来源）", "tCO₂"),
             percent("loss", "原料使用损耗比例")), "tCO₂", lambda v: v["consumed"] * v["loss"] / 100),
    Formula("cod_removed", "厌氧处理去除的有机物", "5.2.4.2.1 式（8）",
            (Field("volume", "经过该厌氧系统的废水量", "m³"), Field("inlet", "进口年度平均 COD 浓度", "kgCOD/m³"),
             Field("outlet", "出口年度平均 COD 浓度", "kgCOD/m³")), "kgCOD", cod_removed),
    Formula("wastewater_factor", "废水厌氧处理甲烷因子", "5.2.4.3 式（9）",
            (Field("capacity", "最大产甲烷能力", "kgCH₄/kgCOD"),
             Field("correction", "甲烷修正系数", "比值", maximum="1")), "kgCH₄/kgCOD",
            lambda v: v["capacity"] * v["correction"]),
    Formula("wastewater_ch4", "废水厌氧处理净甲烷排放当量", "5.2.4.1 式（6）（7）",
            (Field("cod", "总去除有机物", "kgCOD"), Field("sludge", "污泥带走的有机物", "kgCOD"),
             Field("factor", "该处理系统的甲烷因子", "kgCH₄/kgCOD"), Field("recovered", "实际回收的甲烷量", "kgCH₄"),
             gwp("CH₄")), "tCO₂e", wastewater_ch4),
)


def fuel_stocks(v):
    return nonnegative(v["purchased"] + v["opening"] - v["closing"] - v["sold"],
                       "本期燃料净消耗量为负，请核对购销、库存及计量单位。")


def stock_fields(unit):
    return (Field("purchased", "购入量", unit), Field("opening", "期初库存", unit),
            Field("closing", "期末库存", unit), Field("sold", "外销量", unit))


def turnover(key, category, vehicle_unit, liquid):
    fuel = "液体" if liquid else "气体"
    intensity_unit = "kg" if liquid else "m³"
    divisor = 1000 if liquid else 10000
    equation = 6 if liquid else 7
    return Formula(key, f"按道路{category}周转量估算{fuel}燃料消耗", f"5.2.2.2.3 式（{equation}）",
                   (Field("turnover", f"该车型{category}周转量", vehicle_unit),
                    Field("intensity", "单位周转量能耗", f"{intensity_unit}/{vehicle_unit}")),
                   "t" if liquid else "万 m³", lambda v: v["turnover"] * v["intensity"] / divisor)


TRANSPORT = energy_operations(3, 4, 10, 12) + thermal_quantities("5.2.4.2 式（16）（17）") + (
    Formula("fuel_stocks", "按库存折算固体或液体燃料消耗", "5.2.2.2.2 式（5）", stock_fields("t"), "t", fuel_stocks),
    Formula("gas_stocks", "按库存折算气体燃料消耗", "5.2.2.2.2 式（5）", stock_fields("万 m³"), "万 m³", fuel_stocks),
    turnover("passenger_turnover_liquid", "客运", "千人公里", True),
    turnover("freight_turnover_liquid", "货运", "百吨公里", True),
    turnover("passenger_turnover_gas", "客运", "千人公里", False),
    turnover("freight_turnover_gas", "货运", "百吨公里", False),
    Formula("fleet_distance_liquid", "出租或公交按里程估算液体燃料消耗", "5.2.2.2.4 式（8）",
            (Field("distance", "该车型总行驶里程", "km"), Field("intensity", "百公里耗油量", "L/100 km"),
             Field("density", "该燃料密度", "kg/L", exclusive_minimum=True)),
            "t", lambda v: v["distance"] * v["intensity"] * v["density"] / 100000),
    Formula("fleet_distance_gas", "出租或公交按里程估算气体燃料消耗", "5.2.2.2.4 式（9）",
            (Field("distance", "该车型总行驶里程", "km"), Field("intensity", "百公里耗气量", "m³/100 km")),
            "万 m³", lambda v: v["distance"] * v["intensity"] / 1000000),
    Formula("road_urea", "道路车辆尿素尾气净化排放量", "5.2.3.1 式（11）",
            (Field("additive_kg", "SCR 消耗的尿素溶液质量", "kg"), percent("purity", "尿素质量百分比")),
            "tCO₂", lambda v: v["additive_kg"] * v["purity"] * 44 / 6000000),
)

FORMULAS = {
    "gbt_32151_21_2024": FOUNDRY,
    "gbt_32151_22_2024": LIVESTOCK,
    "gbt_32151_23_2024": CROPS,
    "gbt_32151_25_2024": FOOD,
    "gbt_32151_27_2024": TRANSPORT,
}
