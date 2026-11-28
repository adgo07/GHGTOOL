"""Eleven national industry standards, with equation-specific units and boundaries."""

from decimal import Decimal

from .industry_formula import Field, Formula
from .industry_thermal import thermal_quantities

CO2 = "tCO₂"
CO2E = "tCO₂e"
GAS = "万Nm³"
VOLUME = "万m³"


def _pct(key, label):
    return Field(key, label, "%", maximum="100")


def _positive(key, label, unit):
    return Field(key, label, unit, exclusive_minimum=True)


def _nonnegative(value, message):
    if value < 0:
        raise ValueError(message)
    return value


def _product(key, title, clause, label, unit, factor_label="采用的排放因子"):
    return Formula(key, title, clause, (
        Field("quantity", label, unit), Field("factor", factor_label, f"tCO₂/{unit}"),
    ), CO2, lambda v: v["quantity"] * v["factor"])


def _combustion(clause, *, gas=GAS, liquid_only=False, measured=False):
    methods = []
    liquid = "液体" if liquid_only else "固体或液体"
    for key, title, unit in (("fuel_mass", liquid, "t"), ("fuel_gas", "气体", gas)):
        quantity = Field("quantity", f"{title}燃料净消耗量", unit)
        oxidation = _pct("oxidation", "碳氧化率")
        methods.append(Formula(key, f"{title}燃料燃烧（热值法）", clause, (
            quantity, Field("ncv", "低位发热量", f"GJ/{unit}"),
            Field("carbon", "单位热值含碳量", "tC/GJ"), oxidation,
        ), CO2, lambda v: v["quantity"] * v["ncv"] * v["carbon"] * v["oxidation"] * 44 / 1200))
        if measured:
            methods.append(Formula(key + "_carbon", f"{title}燃料燃烧（按燃料含碳量）", clause, (
                quantity, Field("carbon", "单位燃料含碳量", f"tC/{unit}"), oxidation,
            ), CO2, lambda v: v["quantity"] * v["carbon"] * v["oxidation"] * 44 / 1200))
    if not measured:
        methods.append(_product("fuel_from_energy", "已知燃料热量与排放因子", clause, "该种燃料活动数据", "GJ"))
    if measured:
        methods.append(Formula("gas_component_carbon", "单个气体组分对燃料含碳量的贡献", clause, (
            Field("atoms", "该组分每分子碳原子数", "个"), _pct("fraction", "该组分的摩尔分数"),
        ), "tC/" + gas, _component_carbon))
    return tuple(methods)


def _component_carbon(v):
    if v["atoms"] != v["atoms"].to_integral_value():
        raise ValueError("碳原子数应为非负整数。")
    return 12 * v["atoms"] * v["fraction"] * 10 / (Decimal("22.4") * 100)


def _energy(section, first, *, export=True):
    rows = [("bought_power", "购入电力", "购入电量", "MWh"),
            ("bought_heat", "购入热力", "购入热量", "GJ")]
    if export:
        rows.extend((("sold_power", "输出电力扣减量", "输出电量", "MWh"),
                     ("sold_heat", "输出热力扣减量", "输出热量", "GJ")))
    return tuple(_product(key, title, f"{section} 式（{first + i}）", label, unit)
                 for i, (key, title, label, unit) in enumerate(rows))


def _weighted(key, title, clause, quantity, percentage, factor_label):
    return Formula(key, title, clause, (
        Field("quantity", quantity, "t"), _pct("fraction", percentage),
        Field("factor", factor_label, "tCO₂/t"),
    ), CO2, lambda v: v["quantity"] * v["fraction"] * v["factor"] / 100)


def _carbonate(clause):
    return Formula("carbonate_decomposition", "单批原料单种碳酸盐分解", clause, (
        Field("quantity", "本批碳酸盐原料用量", "t"), _pct("purity", "该组分质量分数"),
        Field("co2_fraction", "该组分的 CO₂ 质量分数", "tCO₂/t", maximum="1"),
        _pct("decomposition", "该组分分解率"),
    ), CO2, _carbonate_amount)


def _carbonate_amount(v):
    return v["quantity"] * v["purity"] * v["co2_fraction"] * v["decomposition"] / 10000


def _hfc23_destruction_co2(v):
    return v["destroyed"] * 44 / 70


def _aggregate(key, title, clause, additions, deductions=(), *, unit=CO2):
    fields = tuple(Field(k, label, field_unit) for k, label, field_unit in additions + deductions)
    def evaluate(v):
        return (sum((v[k] for k, _, _ in additions), Decimal(0))
                - sum((v[k] for k, _, _ in deductions), Decimal(0)))
    return Formula(key, title, clause, fields, unit, evaluate)


FUEL = ("fuel", "燃料燃烧排放合计", CO2)
PROCESS = ("process", "过程排放合计", CO2)
PROCESS_EQ = ("process", "过程温室气体排放当量合计", CO2E)
FEED = ("feedstock", "能源作为原材料排放合计", CO2)
WASTE = ("wastewater", "废水厌氧处理排放合计", CO2E)
BOUGHT = (("bought_power", "购入电力对应排放量", CO2), ("bought_heat", "购入热力对应排放量", CO2))
SOLD = (("sold_power", "输出电力对应扣减量", CO2), ("sold_heat", "输出热力对应扣减量", CO2))


def _total(clause, direct, *, export=True, other_deductions=(), unit=CO2):
    return _aggregate("enterprise_total", "企业总量（由已核对分项汇总）", clause, direct + BOUGHT,
                      (SOLD if export else ()) + other_deductions, unit=unit)


MAGNESIUM = (_combustion("5.2.2 式（2）～（4）") + (
    _product("own_ferrosilicon", "自产硅铁工序兰炭还原", "5.2.3 式（5）",
             "自产硅铁产量", "tFeSi"),
    _product("dolomite_adopted", "白云石煅烧（已按纯度取得因子）", "5.2.4 式（6）", "白云石消耗量", "t",
             "该批白云石已按平均纯度取得的因子"),
    _weighted("dolomite", "白云石煅烧", "5.2.4 式（6）（7）",
              "白云石消耗量", "白云石平均纯度", "每吨纯白云石分解参数"),
) + _energy("5.2.5", 8) + (_total("5.2.1 式（1）", (FUEL, FEED, PROCESS)),))

AVIATION = (_combustion("5.2.2 式（2）（3）（5）") + tuple(
    Formula(key, f"运输飞行的生物质混合燃料（{label}）", "5.2.2 式（2）（4）", (
        Field("quantity", "混合燃料净消耗量", unit), Field("ncv", "该混合燃料低位热值", f"GJ/{unit}"),
        _pct("biomass", "混合燃料的生物质含量"), Field("factor", "全部为化石燃料时的排放因子", "tCO₂/GJ"),
    ), CO2, lambda v: v["quantity"] * v["ncv"] * (100 - v["biomass"]) * v["factor"] / 100)
    for key, label, unit in (("blended_flight", "固体或液体", "t"), ("blended_flight_gas", "气体", GAS))
) + _energy("5.2.3", 6) + (_total("5.2.1 式（1）", (FUEL,)),))


def _ceramic_process(v):
    # Compare derived CaCO₃ and MgCO₃ shares before any division or rounding.
    if v["cao"] * 100 * 40 + v["mgo"] * 84 * 56 > 100 * 56 * 40:
        raise ValueError("由氧化物折算的碳酸钙与碳酸镁质量分数合计不能超过 100%。")
    combined = v["cao"] * 40 + v["mgo"] * 56
    return v["dry_mass"] * v["use"] * 44 * combined / (10000 * 56 * 40)


CERAMICS = (_combustion("6.2.2 式（2）～（4）") + (
    Formula("ceramic_carbonates", "单批干原料的碳酸盐分解", "6.2.3 式（5）～（7）", (
        Field("dry_mass", "已扣水的原料消耗量", "t"), _pct("use", "原料利用率"),
        _pct("cao", "原料中氧化钙质量分数"), _pct("mgo", "原料中氧化镁质量分数"),
    ), CO2, _ceramic_process),
) + _energy("6.2.4", 8) + (_total("6.2.1 式（1）", (FUEL, PROCESS)),))


def _wastewater(clause, *, recovery):
    fields = (
        Field("water", "厌氧处理废水量", "m³"), Field("inlet", "进口 COD 年平均浓度", "kgCOD/m³"),
        Field("outlet", "出口 COD 年平均浓度", "kgCOD/m³"),
        Field("potential", "甲烷最大生产能力", "tCH₄/tCOD"),
        Field("mcf", "甲烷修正因子", "比例", maximum="1"),
    )
    if recovery:
        fields += (Field("recovered", "已回收甲烷量", "tCH₄"),)
    def evaluate(v):
        delta = _nonnegative(v["inlet"] - v["outlet"], "出口浓度不得超过进口浓度，请核对同一厌氧系统的浓度。")
        methane = v["water"] * delta * v["potential"] * v["mcf"] / 1000
        if recovery:
            methane = _nonnegative(methane - v["recovered"], "甲烷回收量超过本期产生量，请核对期间和单位。")
        return methane * 21
    measured_fields = (
        Field("cod", "厌氧处理去除的有机物总量", "tCOD"),
        Field("factor", "已取得的该处理系统甲烷排放因子", "tCH₄/tCOD"),
    )
    if recovery:
        measured_fields += (Field("recovered", "已回收甲烷量", "tCH₄"),)

    def from_removed_cod(v):
        methane = v["cod"] * v["factor"] - v.get("recovered", Decimal(0))
        return _nonnegative(methane, "甲烷回收量超过本期产生量，请核对期间和单位。") * 21

    return (
        Formula("wastewater", "厌氧废水处理排放（从水量及浓度计算）", clause, fields, CO2E, evaluate),
        Formula("wastewater_removed_cod", "厌氧废水处理排放（已知去除有机物总量）", clause,
                measured_fields, CO2E, from_removed_cod),
    )


TEXTILES = (_combustion("5.2.2 式（2）～（4）") + (
    _weighted("carbonate_adopted", "实际释放 CO₂ 的碳酸盐（已知因子）", "5.2.3 式（5）",
              "剔除不释放 CO₂ 部分后的用量", "该碳酸盐纯度", "每吨纯碳酸盐的采用因子"),
    Formula("carbonate", "实际分解的一种碳酸盐", "5.2.3 式（5）（6）", (
        Field("quantity", "剔除不释放 CO₂ 部分后的用量", "t"), _pct("purity", "该碳酸盐纯度"),
        _positive("molar_mass", "该碳酸盐相对分子质量", "无量纲"),
    ), CO2, lambda v: v["quantity"] * v["purity"] * 44 / (100 * v["molar_mass"])),
) + _wastewater("5.2.4 式（7）～（10）", recovery=True) + _energy("5.2.5", 11) + thermal_quantities("5.2.5 式（15）（16）")
    + (_total("5.2.1 式（1）", (FUEL, PROCESS, WASTE), unit=CO2E),))

NONFERROUS = (_combustion("6.2.2 式（2）～（4）") + (
    _product("reductant_solid_liquid", "固体或液体还原剂", "6.2.3 式（5）", "作还原剂的消耗量", "t"),
    _product("reductant_gas", "气体还原剂", "6.2.3 式（5）", "作还原剂的消耗量", GAS),
    _product("oxalic_adopted", "工业草酸（已按纯度折算的因子）", "6.2.4 式（7）", "工业草酸消耗量", "t"),
    _weighted("oxalic_purity", "工业草酸（从纯料因子计算）", "6.2.4 式（7）（9）",
              "工业草酸消耗量", "草酸质量分数", "纯工业草酸分解因子"),
    _product("carbonate", "单种碳酸盐分解", "6.2.4 式（8）", "该种碳酸盐消耗量", "t"),
) + _energy("6.2.5", 10) + thermal_quantities("6.2.5 式（14）（15）")
    + (_total("6.2.1 式（1）", (FUEL, FEED, PROCESS)),))


def _hfc_remainder(v):
    remaining = _nonnegative(v["generated"] - v["recovered"] - v["destroyed"],
                             "回收量与实际销毁量合计不能超过同一期间的副产量。")
    return remaining * v["gwp"]


_FLUORO_CARBONATE = _carbonate("6.2.3.2 式（6）")
_HFC23_DESTROYED = (Field("destroyed", "实际销毁的 HFC-23", "tHFC-23"),)
_HFC23_BALANCE = (
    Field("generated", "各生产线副产 HFC-23 合计", "tHFC-23"), Field("recovered", "回收量", "tHFC-23"),
    *_HFC23_DESTROYED, _positive("gwp", "HFC-23 全球变暖潜势", "tCO₂e/tHFC-23"),
)


def _hfc23_process(v):
    # The same destroyed tonnage both removes HFC-23 and produces CO₂.
    return _hfc_remainder(v) + _hfc23_destruction_co2(v)

FLUOROCHEMICAL = (_combustion("6.2.2 式（2）～（4）", measured=True) + (
    _FLUORO_CARBONATE,
    # 式（5）直接将下列两项 CO₂ 的质量数值计入过程当量。不能再乘 HFC-23 的 GWP。
    Formula("carbonate_process_co2e", "碳酸盐分解计入过程当量", "6.2.3.1～6.2.3.2 式（5）（6）",
            _FLUORO_CARBONATE.fields, CO2E, _carbonate_amount),
    Formula("destroyed_process_co2e", "HFC-23 销毁形成的 CO₂ 计入过程当量",
            "6.2.3.1、6.2.3.4 式（5）（9）", _HFC23_DESTROYED, CO2E, _hfc23_destruction_co2),
    Formula("hfc23_remaining", "HCFC-22 生产的 HFC-23 排放", "6.2.3.3 式（7）",
            _HFC23_BALANCE, CO2E, _hfc_remainder),
    Formula("hfc23_process", "HCFC-22 副产 HFC-23 与销毁转化 CO₂ 合计",
            "6.2.3.1、6.2.3.3、6.2.3.4 式（5）（7）（9）", _HFC23_BALANCE, CO2E, _hfc23_process),
    Formula("hfc23_destroyed_mass", "销毁装置实际销毁量", "6.2.3.3 式（8）", (
        Field("inlet", "进入装置的 HFC-23", "tHFC-23"), Field("outlet", "出口含旁路排出的 HFC-23", "tHFC-23"),
    ), "tHFC-23", lambda v: _nonnegative(v["inlet"] - v["outlet"], "装置出口量超过进口量。")),
    Formula("hfc23_destroyed_co2", "HFC-23 销毁形成的 CO₂", "6.2.3.4 式（9）",
            _HFC23_DESTROYED, CO2, _hfc23_destruction_co2),
    Formula("f_product", "单种含氟产品的副产物及逃逸排放", "6.2.3.5 式（10）", (
        Field("production", "具体产品产量", "t"), _pct("emission_pct", "综合排放因子"),
        _positive("gwp", "该具体品种全球变暖潜势", "tCO₂e/t"),
    ), CO2E, lambda v: v["production"] * v["emission_pct"] * v["gwp"] / 100),
    _aggregate("process_total", "工业过程当量汇总", "6.2.3.1 式（5）", (
        ("carbonate", "碳酸盐分解", CO2), ("hfc23", "HCFC-22 生产排放的 HFC-23 当量", CO2E),
        ("destroyed_co2", "实际销毁 HFC-23 转化的 CO₂", CO2), ("f_products", "各含氟产品生产排放当量合计", CO2E),
    ), unit=CO2E),
) + _energy("6.2.4", 11) + thermal_quantities("6.2.4 式（15）（16）")
    + (_total("6.2.1 式（1）", (FUEL, PROCESS_EQ), unit=CO2E),))

FORGING = (_combustion("6.2.2 式（2）～（4）") + _energy("6.2.3、6.2.4", 5, export=False)
           + thermal_quantities("6.2.4 式（8）（9）")
           + (_total("6.2.1 式（1）", (FUEL,), export=False),))


def _molecular_factor(v):
    if v["atoms"] != v["atoms"].to_integral_value():
        raise ValueError("碳原子数应为非负整数。")
    if 12 * v["atoms"] > v["molecular_mass"]:
        raise ValueError("碳原子质量合计超过材料分子质量。")
    return 44 * v["atoms"] / v["molecular_mass"]


HEAT_TREATMENT = (_combustion("5.2.2 式（3）～（5）", liquid_only=True) + (
    _weighted("process_material", "单个生产系统的含碳工艺材料", "5.2.3 式（6）",
              "工艺材料消耗量", "工艺材料浓度", "工艺材料排放因子"),
    Formula("molecular_factor", "按工艺材料分子式取得因子", "5.2.3 式（7）", (
        Field("atoms", "每分子碳原子数", "个"), _positive("molecular_mass", "工艺材料相对分子质量", "无量纲"),
    ), "tCO₂/t", _molecular_factor),
    Formula("carbon_factor", "按材料含碳量取得因子", "5.2.3 式（8）", (
        _pct("carbon", "工艺材料含碳质量分数"),
    ), "tCO₂/t", lambda v: v["carbon"] * 44 / 1200),
) + _energy("5.2.4、5.2.5", 9, export=False) + thermal_quantities("5.2.5 式（12）（13）") + (
    _aggregate("system_total", "单个生产系统排放合计", "5.2.1 式（2）", (FUEL, PROCESS) + BOUGHT),
    _aggregate("enterprise_total", "企业总量（相加三类生产系统）", "5.2.1 式（1）", (
        ("main", "主要生产系统排放量", CO2), ("auxiliary", "辅助生产系统排放量", CO2),
        ("ancillary", "附属生产系统排放量", CO2))),
    Formula("production_value_intensity", "万元产值二氧化碳排放量", "3.13、7.3", (
        Field("emissions", "核算周期企业总排放", CO2), _positive("output", "同一周期产值", "万元"),
    ), "tCO₂/万元", lambda v: v["emissions"] / v["output"]),
))


# 式（2）的活动有系统归属才可计入式（1）。通用试算及系统小计仅供复核，
# 正式逐条归集使用下列带系统身份的末级活动，公式和输入校验沿用同一对象。
def _heat_system_methods(base):
    systems = (("main", "主要生产系统"), ("auxiliary", "辅助生产系统"), ("ancillary", "附属生产系统"))
    terminal = {"fuel_mass", "fuel_gas", "fuel_from_energy", "process_material", "bought_power", "bought_heat"}
    selected = [activity for activity in base if activity.key in terminal]
    methods, postings = [], {}
    for system_key, system_label in systems:
        for activity in selected:
            key = f"{system_key}_{activity.key}"
            methods.append(Formula(key, f"{system_label}：{activity.title}",
                                   f"5.2.1 式（1）（2）；{activity.clause}",
                                   activity.fields, activity.unit, activity.evaluate))
            postings[key] = system_key
    return tuple(methods), postings


_HEAT_SYSTEM_METHODS, HEAT_TREATMENT_POSTINGS = _heat_system_methods(HEAT_TREATMENT)
HEAT_TREATMENT += _HEAT_SYSTEM_METHODS

FURNITURE = (_combustion("6.2.2 式（2）～（4）")
             + _wastewater("6.2.3 式（5）～（8）", recovery=False)
             + _energy("6.2.4、6.2.5", 9, export=False) + thermal_quantities("6.2.5 式（11）（12）")
             + (_total("6.2.1 式（1）", (FUEL, WASTE), export=False, unit=CO2E),))


def _inventory(v):
    return _nonnegative(v["opening"] + v["purchased"] - v["closing"] - v["exported"],
                        "期末库存和外销量合计超过期初库存与购入量之和。")


def _untreated(v):
    return 1 - v["collection"] * v["removal"] / 10000


ELECTRONICS = (_combustion("5.2.2 式（2）～（4）", gas=VOLUME) + (
    Formula("gas_inventory", "原料气的实际使用量", "5.2.3.2 式（8）", (
        Field("opening", "期初库存量", "t"), Field("purchased", "购入量", "t"),
        Field("closing", "期末库存量", "t"), Field("exported", "外售或输出量", "t"),
    ), "t", _inventory),
    Formula("process_gas", "刻蚀与清洗的单种原料气排放", "5.2.3.1 式（6）", (
        Field("used", "原料气使用量", "t"), _pct("residual", "容器残余比例"),
        _pct("utilization", "原料气利用率"), _pct("collection", "对该原料气的收集效率"),
        _pct("removal", "对该原料气的去除效率"), _positive("gwp", "原料气全球变暖潜势", "tCO₂e/t"),
    ), CO2E, lambda v: v["used"] * (100 - v["residual"]) * (100 - v["utilization"])
                         * _untreated(v) * v["gwp"] / 10000),
    Formula("process_byproduct", "单种原料气产生的一种副产品排放", "5.2.3.1 式（7）", (
        Field("used", "对应原料气使用量", "t"), _pct("residual", "容器残余比例"),
        Field("yield", "该副产品的转化因子", "t副产品/t原料气"), _pct("collection", "对该副产品的收集效率"),
        _pct("removal", "对该副产品的去除效率"), _positive("gwp", "副产品全球变暖潜势", "tCO₂e/t"),
    ), CO2E, lambda v: v["used"] * (100 - v["residual"]) * v["yield"] * _untreated(v) * v["gwp"] / 100),
    _aggregate("process_total", "刻蚀与清洗的全部过程排放", "5.2.3.1 式（5）", (
        ("raw", "所有原料气排放当量合计", CO2E), ("byproduct", "所有副产品排放当量合计", CO2E)), unit=CO2E),
) + _energy("5.2.4", 9) + thermal_quantities("5.2.4 式（13）（14）")
    + (_total("5.2.1 式（1）", (FUEL, PROCESS_EQ), unit=CO2E),))

MINING = (_combustion("5.2.2 式（2）～（4）", gas=VOLUME, measured=True) + (
    _carbonate("5.2.3 式（5）"),
    Formula("carbonation", "碳化工艺吸收的 CO₂（扣减额）", "5.2.4 式（6）", (
        Field("quantity", "碳化产物产量", "t"), _pct("purity", "产物中该碳酸盐质量分数"),
        Field("co2_fraction", "该碳酸盐的 CO₂ 质量分数", "tCO₂/t", maximum="1"),
    ), CO2, lambda v: v["quantity"] * v["purity"] * v["co2_fraction"] / 100),
) + _energy("5.2.5", 7) + thermal_quantities("5.2.5 式（11）（12）")
    + (_total("5.2.1 式（1）", (FUEL, ("carbonate", "碳酸盐分解排放合计", CO2)),
              other_deductions=(("absorbed", "碳化工艺吸收量合计", CO2),)),))

FORMULAS = {
    "gbt_32151_3_2015": MAGNESIUM,
    "gbt_32151_6_2015": AVIATION,
    "gbt_32151_9_2023": CERAMICS,
    "gbt_32151_12_2018": TEXTILES,
    "gbt_32151_14_2023": NONFERROUS,
    "gbt_32151_17_2023": FLUOROCHEMICAL,
    "gbt_32151_18_2024": FORGING,
    "gbt_32151_19_2024": HEAT_TREATMENT,
    "gbt_32151_20_2024": FURNITURE,
    "gbt_32151_24_2024": ELECTRONICS,
    "gbt_32151_28_2024": MINING,
}
