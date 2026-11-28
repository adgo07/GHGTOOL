"""Subcalculations for GB/T 32151 Parts 29–33 and 35–40, in the units shown."""
from decimal import Decimal

from packages.standards.industry_formula import Field, Formula
from packages.standards.industry_thermal import thermal_quantities

CO2 = "tCO₂"
EQ = "tCO₂e"
NORMAL_GAS = "万Nm³"
CO2_GWP = Decimal("1")  # GWP of the reference gas, tCO₂e/tCO₂.


def pct(key, title):
    return Field(key, title, "%", maximum="100")


def gwp():
    return Field("gwp", "该种气体采用的全球变暖潜势", "tCO₂e/t气体", exclusive_minimum=True)


def carbon_dioxide(carbon):
    return carbon * 44 / 12


def positive_balance(value, message):
    if value < 0:
        raise ValueError(message)
    return value


def mass_times_factor(values):
    return values["amount"] * values["factor"]


def fuel_by_heat(key, title, clause, unit):
    return Formula(key, title, clause, (
        Field("amount", "本种燃料净消耗量", unit),
        Field("ncv", "按相同计量基准的低位发热量", f"GJ/{unit}"),
        Field("carbon", "单位热值含碳量", "tC/GJ"), pct("oxidation", "碳氧化率"),
    ), CO2, lambda v: carbon_dioxide(v["amount"] * v["ncv"] * v["carbon"] * v["oxidation"] / 100))


def fuels(clause, gas=NORMAL_GAS, prefix=""):
    return (fuel_by_heat("fuel_mass", prefix + "固液化石燃料燃烧", clause, "t"),
            fuel_by_heat("fuel_gas", prefix + "气体化石燃料燃烧", clause, gas))


def energy_flows(numbers):
    """Each supplied number follows the individual standard's formula ordering."""
    flows = (("power_in", "购入电力", "MWh"), ("heat_in", "购入热力", "GJ"),
             ("power_out", "输出电力", "MWh"), ("heat_out", "输出热力", "GJ"))
    formulas = []
    for (key, title, unit), number in zip(flows, numbers):
        formulas.append(Formula(key, title + "对应的排放量", f"式（{number}）", (
            Field("amount", title + "计量值", unit),
            Field("factor", "对应排放因子", f"tCO₂/{unit}"),
        ), CO2, mass_times_factor))
    return tuple(formulas)


def heat_amounts(steam_eq, water_eq):
    return thermal_quantities(f"蒸汽式（{steam_eq}）、热水式（{water_eq}）")


def aggregate(unit, sources, *, exported=True, deduction=None, unit_scope=False, co2_mass_fields=()):
    components = (("fuel", "化石燃料燃烧"), *sources, ("power_in", "购入电力"), ("heat_in", "购入热力"))
    subtract = (("power_out", "输出电力"), ("heat_out", "输出热力")) if exported else ()
    if deduction:
        subtract += (deduction,)
    fields = tuple(Field(k, title + "分项合计", CO2 if k in co2_mass_fields else unit)
                   for k, title in components + subtract)
    title = "企业合计（分别汇总各核算单元的同类分项）" if unit_scope else "已核企业分项合计"
    def evaluate(v):
        # Where equation (1) specifies a CO₂ mass term alongside CO₂e terms,
        # characterize only the identified CO₂ by its GWP before addition.
        def contribution(key):
            return v[key] * CO2_GWP if key in co2_mass_fields else v[key]
        return sum(contribution(k) for k, _ in components) - sum(contribution(k) for k, _ in subtract)

    return Formula("subtotal", title, "式（1）", fields, unit, evaluate)


def inventory(v):
    return positive_balance(v["begin"] + v["purchase"] - v["end"] - v["out"],
                            "期末库存及转出量超过期初库存与购入量，请核对同一期间。")


def inventory_fields(out_label):
    return (Field("begin", "期初库存", "t"), Field("purchase", "本期购入", "t"),
            Field("end", "期末库存", "t"), Field("out", out_label, "t"))


def integer_count(value, label):
    if value != value.to_integral_value():
        raise ValueError(f"{label}应为整数。")
    return value


def product_fill(v):
    return positive_balance(v["before"] - v["after"] - v["loss"], "瓶内质量差小于充装损失。")


def mixed_welding(v):
    # Average molar mass uses volume fractions normalized to a sum of one.
    numerator = v["volume_pct"] * 44
    denominator = 100 * v["molar_mass"]
    if numerator > denominator:
        raise ValueError("保护气二氧化碳质量分数超过100%，请核对体积分数和混合气摩尔质量。")
    return v["mass"] * numerator / denominator


MECHANICAL = (
    *fuels("5.2.2 式（2）～（4）", "万m³"),
    Formula("charge_loss", "单个连接点充装损失", "5.2.3.2 式（10）", (
        Field("events", "该连接点充装次数", "次"), Field("loss", "按气种的单次损失", "t/次"),
    ), "t", lambda v: integer_count(v["events"], "充装次数") * v["loss"]),
    Formula("fill_weighed", "按容器前后称重求实际入产品量", "式（8）", (
        Field("before", "充装前容器气体质量", "t"), Field("after", "充装后容器气体质量", "t"),
        Field("loss", "各连接点充装损失合计", "t"),
    ), "t", product_fill),
    Formula("fill_metered", "按流量计求实际入产品量", "式（9）", (
        Field("meter", "计量充装量", "t"), Field("loss", "各连接点充装损失合计", "t"),
    ), "t", lambda v: positive_balance(v["meter"] - v["loss"], "充装损失超过计量充装量。")),
    Formula("equipment_leak", "按气种核算设备制造泄漏", "5.2.3.2 式（7）", (
        *inventory_fields("实际进入产品的质量"), gwp(),
    ), EQ, lambda v: inventory(v) * v["gwp"]),
    Formula("welding_usage", "保护气使用量（购销存）", "5.2.3.3 式（13）",
            inventory_fields("本期售出量"), "t", inventory),
    Formula("welding_co2", "保护焊混合气的二氧化碳排放", "5.2.3.3 式（12）", (
        Field("mass", "该种保护气使用量", "t"), pct("volume_pct", "二氧化碳体积分数"),
        Field("molar_mass", "各组分按体积分数加权的平均摩尔质量", "g/mol", exclusive_minimum=True),
    ), CO2, mixed_welding),
    *energy_flows((14, 15, 16, 17)), *heat_amounts(19, 18),
    aggregate(EQ, (("process", "设备制造泄漏及保护焊"),),
              co2_mass_fields=("fuel", "power_in", "heat_in", "power_out", "heat_out")),
)

SHIPPING = (
    Formula("ship_fuel", "船用燃料（按质量计）", "5.2.2.2 式（3）", (
        Field("amount", "本种实际消耗的船用化石燃料", "t"),
        Field("factor", "该燃料质量排放因子", "tCO₂/t"),
    ), CO2, mass_times_factor),
    *fuels("5.2.2.3 式（4）～（6）", "万m³", "非船用"),
    *energy_flows((7, 8, 9, 10)), *heat_amounts(12, 11), aggregate(CO2, ()),
)


def removed_cod(v):
    return positive_balance(v["volume"] * (v["cod_in"] - v["cod_out"]),
                            "出口COD高于进口，请核对同一废水系统的进出水浓度。")


def wastewater(clause, *, sludge, recovered_kg, methane_gwp, measured_cod=False):
    recovery_unit = "kgCH₄" if recovered_kg else "tCH₄"
    fields = (Field("volume", "厌氧处理废水量", "m³"),
              Field("cod_in", "进口COD浓度", "kgCOD/m³"), Field("cod_out", "出口COD浓度", "kgCOD/m³"))
    if measured_cod:
        fields = (Field("removed", "企业统计的厌氧处理去除COD总量", "kgCOD"),)
    if sludge:
        fields += (Field("sludge", "污泥移出的有机物量", "kgCOD"),)
    fields += (Field("ef", "实际采用的甲烷排放因子", "kgCH₄/kgCOD" if sludge else "tCH₄/tCOD"),
               Field("recovered", "本处理单元回收甲烷量", recovery_unit))

    def evaluate(v):
        removed = v["removed"] if measured_cod else removed_cod(v)
        cod = positive_balance(removed - v.get("sludge", 0), "污泥移出COD超过已去除COD。")
        generated = cod * v["ef"] / 1000
        recovered = v["recovered"] / 1000 if recovered_kg else v["recovered"]
        return positive_balance(generated - recovered, "回收甲烷超过本单元生成量。") * Decimal(methane_gwp)

    key = "wastewater_cod" if measured_cod else "wastewater"
    title = "按已统计去除COD量计算废水甲烷" if measured_cod else "按废水量及进出COD浓度计算甲烷"
    return Formula(key, title, clause, fields, EQ, evaluate)


def methane_factor(clause):
    return Formula("methane_factor", "厌氧处理甲烷排放因子", clause, (
        Field("potential", "最大甲烷生产潜力", "kgCH₄/kgCOD"),
        Field("mcf", "处理系统甲烷修正因子", "比例", maximum="1"),
    ), "kgCH₄/kgCOD", lambda v: v["potential"] * v["mcf"])


WOOD = (
    *fuels("6.2.2 式（2）～（4）"),
    wastewater("6.2.3 式（5）～（7）", sludge=True, recovered_kg=True, methane_gwp="21"),
    wastewater("6.2.3.2.1 及式（5）（6）", sludge=True, recovered_kg=True, methane_gwp="21", measured_cod=True),
    methane_factor("6.2.3 式（8）"), *energy_flows((9, 11, 10, 12)), *heat_amounts(14, 13),
    aggregate(EQ, (("process", "废水厌氧处理"),)),
)


def carbonate(clause):
    return Formula("carbonate", "碳酸盐分解（单批原料单组分）", clause, (
        Field("mass", "本批原料消耗量", "t"), pct("fraction", "该碳酸盐组分质量分数"),
        Field("factor", "纯碳酸盐的排放因子", "tCO₂/t"), pct("decomposed", "该组分分解比例"),
    ), CO2, lambda v: v["mass"] * v["fraction"] * v["factor"] * v["decomposed"] / 10000)


def material_carbon_inputs(clause):
    return tuple(
        Formula(key, f"单条{label}物料的碳量", clause, (
            Field("amount", "该物料的用量或产量", unit),
            Field("carbon", "该物料含碳量", f"tC/{unit}", maximum="1" if unit == "t" else None),
        ), "tC", lambda v: v["amount"] * v["carbon"])
        for key, label, unit in (("material_mass_carbon", "固液", "t"),
                                 ("material_gas_carbon", "气态", NORMAL_GAS))
    )


def process_carbon(clause):
    return Formula("feed_balance", "原料投入、产品和其他输出的碳平衡", clause, (
        Field("input", "所有原料投入碳量合计", "tC"), Field("product", "产品带出碳量合计", "tC"),
        Field("other", "其他输出带出碳量合计", "tC"),
    ), CO2, lambda v: carbon_dioxide(v["input"] - v["product"] - v["other"]))


def fuel_by_carbon():
    result = []
    for key, label, unit in (("burn_mass", "固液", "t"), ("burn_gas", "气态", NORMAL_GAS)):
        result.append(Formula(key, label + "燃料按实测含碳量核算", "6.2.2 式（2）", (
            Field("amount", "第j种燃料消耗量", unit), Field("carbon", "对应含碳量", f"tC/{unit}",
                    maximum="1" if unit == "t" else None), pct("oxidation", "碳氧化率"),
        ), CO2, lambda v: carbon_dioxide(v["amount"] * v["carbon"] * v["oxidation"] / 100)))
    result.append(Formula("gas_component_carbon", "气体燃料单组分对含碳量的贡献", "6.2.2 式（3）", (
        Field("atoms", "该分子含碳原子数", "个"), pct("volume_pct", "该组分体积分数"),
    ), "tC/万Nm³", lambda v: 12 * integer_count(v["atoms"], "分子含碳原子数") * v["volume_pct"] / (Decimal("22.4") * 10)))
    return tuple(result)


def gas_treatment(clause):
    return Formula("waste_gas", "废气处理总烃氧化", clause, (
        Field("volume", "废气处理量", "m³"), Field("thc", "以甲烷计的总烃质量浓度", "mg/m³"),
        pct("oxidation", "有机物碳氧化率"),
    ), CO2, lambda v: v["volume"] * v["thc"] * v["oxidation"] * 44 / (100 * 10**9 * 16))


def solid_waste(clause):
    return Formula("waste_solid", "固体废物焚烧", clause, (
        Field("mass", "焚烧质量", "t"), pct("carbon", "总碳质量分数"),
        pct("fossil", "矿物碳占总碳的比例"), pct("efficiency", "焚烧效率"),
    ), CO2, lambda v: carbon_dioxide(v["mass"] * v["carbon"] * v["fossil"] * v["efficiency"] / 100**3))


def measured_gas(key, title, clause, fixed_gwp=None):
    fields = (Field("volume", "对应气体体积", "m³"), Field("concentration", "该温室气体质量浓度", "mg/m³"))
    if fixed_gwp is None:
        fields += (gwp(),)
    return Formula(key, title, clause, fields, EQ, lambda v:
                   v["volume"] * v["concentration"] * v.get("gwp", fixed_gwp) / 10**9)


def co2_usage(label, gas_no, liquid_no):
    return (
        Formula("co2_gas", label + "（气态）", f"式（{gas_no}）", (
            Field("volume", label + "气体体积", NORMAL_GAS), pct("purity", "二氧化碳体积纯度"),
        ), CO2, lambda v: v["volume"] * v["purity"] * Decimal("19.77") / 100),
        Formula("co2_liquid", label + "（液态）", f"式（{liquid_no}）", (
            Field("mass", label + "液体质量", "t"), pct("purity", "二氧化碳质量纯度"),
        ), CO2, lambda v: v["mass"] * v["purity"] / 100),
    )


PAINT = (
    *fuels("6.2.2 式（2）（4）"), *fuel_by_carbon(), *material_carbon_inputs("式（8）"), process_carbon("6.2.3.2 式（8）"),
    measured_gas("fluorinated", "含氟聚合物生产的单种含氟气体", "6.2.3.2 式（9）"),
    wastewater("6.2.3.3 式（10），单种废水", sludge=False, recovered_kg=False, methane_gwp="21"),
    methane_factor("式（11）"), gas_treatment("式（12）"), solid_waste("式（13）"),
    Formula("fugitive", "设备填充单种温室气体逸散", "式（14）", (
        Field("mass", "填充量", "t"), pct("purity", "该气体质量纯度"), gwp(),
    ), EQ, lambda v: v["mass"] * v["purity"] * v["gwp"] / 100),
    *energy_flows((15, 16, 17, 18)), *heat_amounts(20, 19),
    *co2_usage("用作合成原料并固化入产品的二氧化碳", 21, 22),
    aggregate(EQ, (("process", "生产、废弃物及逸散"),), deduction=("co2", "作合成原料并固化的CO₂"),
              unit_scope=True),
)

PIGMENT = (
    *fuels("6.2.2 式（2）（4）"), *fuel_by_carbon(), *material_carbon_inputs("式（6）"), process_carbon("6.2.3.2 式（6）"),
    carbonate("6.2.3.3 式（7）"),
    Formula("reductant", "化石碳还原剂氧化", "式（8）", (
        Field("mass", "还原剂消耗量", "t"), pct("carbon", "还原剂含碳量"), pct("oxidation", "碳氧化率"),
    ), CO2, lambda v: carbon_dioxide(v["mass"] * v["carbon"] * v["oxidation"] / 10000)),
    wastewater("6.2.4 式（10）", sludge=True, recovered_kg=False, methane_gwp="27.9"), methane_factor("式（11）"),
    gas_treatment("式（13）"), measured_gas("nitrous_oxide", "排出废气中的氧化亚氮", "式（14）", fixed_gwp=273),
    solid_waste("式（15）"), *co2_usage("回收且对外供应的二氧化碳", 16, 17),
    *energy_flows((18, 19, 20, 21)), *heat_amounts(23, 22),
    aggregate(EQ, (("process", "生产过程"), ("waste", "废弃物处理处置")), deduction=("co2", "回收且外供CO₂")),
)

GLASS_FIBER = (
    *fuels("6.2 式（2）～（4）"), carbonate("6.3 式（5）"), *energy_flows((6, 7, 10, 11)),
    *heat_amounts(8, 9), aggregate(CO2, (("process", "原料碳酸盐分解"),)),
)

INSULATION = (
    *fuels("6.2 式（2）～（4）"), carbonate("6.3 式（6）"),
    Formula("carbon_oxidation", "炭黑或石墨电极氧化", "6.3 式（7）", (
        Field("mass", "炭黑或石墨电极消耗量", "t"), pct("carbon", "含碳量"),
    ), CO2, lambda v: carbon_dioxide(v["mass"] * v["carbon"] / 100)),
    Formula("direct_co2", "生产过程直接消耗的二氧化碳", "6.3.1 式（5）直接消耗项", (
        Field("mass", "直接消耗的二氧化碳质量", "t"),
    ), CO2, lambda v: v["mass"]),
    Formula("process", "绝热材料过程分项合计", "6.3 式（5）", (
        Field("carbonate", "碳酸盐分解排放量", CO2), Field("oxidation", "炭黑或电极氧化排放量", CO2),
        Field("direct", "生产过程直接消耗的二氧化碳", "t"),
    ), CO2, lambda v: v["carbonate"] + v["oxidation"] + v["direct"]),
    *energy_flows((8, 9, 12, 13)), *heat_amounts(10, 11),
    aggregate(CO2, (("process", "分解、氧化与生产直接消耗"),)),
)


def brick_carbonate(v):
    # CaO and MgO are entered as percentages, with 56/100 and 40/84 oxide yields.
    if 125 * v["cao"] + 147 * v["mgo"] > 7000:
        raise ValueError("折算的碳酸盐质量分数合计超过100%，请核对干基和检测口径。")
    return v["mass"] * (v["cao"] * 44 / 56 + v["mgo"] * 44 / 40) / 100


BRICK = (
    *fuels("6.2 式（2）～（4）"),
    Formula("brick_carbonate", "干基原料中的钙、镁碳酸盐分解", "6.3 式（5）～（7）", (
        Field("mass", "原料净消耗量（干基）", "t"), pct("cao", "氧化钙质量分数"), pct("mgo", "氧化镁质量分数"),
    ), CO2, brick_carbonate),
    fuel_by_heat("gangue", "替代原燃料的煤矸石燃烧", "6.4 附录D式（D.1）～（D.3）", "t"),
    *energy_flows((8, 9, 12, 13)), *heat_amounts(10, 11),
    aggregate(CO2, (("process", "原料碳酸盐分解"), ("gangue", "煤矸石替代原燃料燃烧"))),
)


def building_energy_only(*, exports):
    numbers = (5, 6, 9, 10) if exports else (5, 6)
    return (*fuels("6.2 式（2）～（4）"), *energy_flows(numbers),
            *heat_amounts(7, 8), aggregate(CO2, (), exported=exports))


FORMULAS = {
    "gbt_32151_29_2024": MECHANICAL,
    "gbt_32151_30_2024": SHIPPING,
    "gbt_32151_31_2024": WOOD,
    "gbt_32151_32_2024": PAINT,
    "gbt_32151_33_2025": PIGMENT,
    "gbt_32151_35_2025": GLASS_FIBER,
    "gbt_32151_36_2024": INSULATION,
    "gbt_32151_37_2024": BRICK,
    "gbt_32151_38_2024": building_energy_only(exports=True),
    "gbt_32151_39_2025": building_energy_only(exports=False),
    "gbt_32151_40_2025": building_energy_only(exports=True),
}
