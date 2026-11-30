"""七项行业标准的分项公式。各标准的适用角色、字段单位和式号逐项声明。"""
from dataclasses import replace
from decimal import Decimal

from packages.standards.industry_formula import Field, Formula
from packages.standards.industry_thermal import thermal_quantities


TONNES_CO2 = "tCO₂"
TONNES_CO2E = "tCO₂e"
GAS = "万Nm³"


def _percent(key, label):
    return Field(key, label, "%", maximum="100")


def _positive(key, label, unit):
    return Field(key, label, unit, exclusive_minimum=True)


def _nonnegative_difference(difference, message):
    if difference < 0:
        raise ValueError(message)
    return difference


def _carbon_to_co2(carbon):
    return carbon * 44 / 12


def _fuel(key, title, clause, unit):
    return Formula(key, title, clause, (
        Field("quantity", "本种化石燃料净消耗量", unit),
        Field("ncv", "低位发热量", f"GJ/{unit}"),
        Field("carbon_per_gj", "单位热值含碳量", "tC/GJ"),
        _percent("oxidation_pct", "碳氧化率"),
    ), TONNES_CO2, lambda v: _carbon_to_co2(
        v["quantity"] * v["ncv"] * v["carbon_per_gj"] * v["oxidation_pct"] / 100))


def _fuels(clause):
    return (_fuel("fuel_solid", "化石燃料燃烧（固体或液体）", clause, "t"),
            _fuel("fuel_gas", "化石燃料燃烧（气体）", clause, GAS))


def _quantity_factor(key, title, clause, label, unit, factor_label="采用的排放因子"):
    return Formula(key, title, clause, (Field("quantity", label, unit),
                   Field("factor", factor_label, f"tCO₂/{unit}")), TONNES_CO2,
                   lambda v: v["quantity"] * v["factor"])


def _energy(clause, *, oil=False):
    heat = "热力（含计量导热油）" if oil else "热力"
    return (
        _quantity_factor("bought_power", "购入电力", clause, "购入电量", "MWh"),
        _quantity_factor("bought_heat", f"购入{heat}", clause, "购入的计量热量", "GJ"),
        _quantity_factor("sold_power", "输出电力（扣减额）", clause, "输出电量", "MWh"),
        _quantity_factor("sold_heat", f"输出{heat}（扣减额）", clause, "输出的计量热量", "GJ"),
    )


def _purity_factor(key, title, clause, label):
    return Formula(key, title, clause, (
        Field("quantity", label, "t"), _percent("purity_pct", "有效成分质量分数"),
        Field("factor", "对应纯组分排放因子", "tCO₂/t"),
    ), TONNES_CO2, lambda v: v["quantity"] * v["purity_pct"] * v["factor"] / 100)


def _desulfurization(clause):
    return Formula("desulfurization", "脱硫剂单批单组分分解", clause, (
        Field("quantity", "脱硫剂质量", "t"), _percent("purity_pct", "该碳酸盐组分质量分数"),
        Field("factor", "完全分解时的组分排放因子", "tCO₂/t"), _percent("conversion_pct", "该组分转化率"),
    ), TONNES_CO2, lambda v: v["quantity"] * v["purity_pct"] * v["factor"] * v["conversion_pct"] / 10000)


def _coal_oxidation(v):
    # Only fly-ash carbon is divided by the collection efficiency in equation (6).
    input_carbon = v["quantity"] * v["ncv"] * v["carbon_per_gj"]
    slag_carbon = v["slag_t"] * v["slag_pct"] / 100
    fly_ash_carbon = v["fly_ash_t"] * v["fly_ash_pct"] / v["collection_pct"]
    burned_carbon = _nonnegative_difference(input_carbon - slag_carbon - fly_ash_carbon,
                                            "灰渣残留碳量超过了入炉煤碳量，请核对年度数据。")
    return burned_carbon * 100 / input_carbon


POWER = _fuels("5.2.2 式（2）～（4）") + (
    Formula("coal_heat", "入炉煤分期活动水平", "5.2.2.2 式（3）",
            (Field("quantity", "该期耗煤量", "t"), Field("ncv", "该期收到基低位发热量", "GJ/t")),
            "GJ", lambda v: v["quantity"] * v["ncv"]),
    Formula("coal_month_carbon", "入炉煤月单位热值含碳量", "5.2.2.3.2 式（5）", (
        _percent("element_pct", "本月元素碳质量分数"), _positive("ncv", "同基准月低位发热量", "GJ/t"),
    ), "tC/GJ", lambda v: v["element_pct"] / 100 / v["ncv"]),
    Formula("coal_annual_ncv", "年平均低位发热量（按日耗煤量加权）", "5.2.2.2.3", (
        Field("energy", "各日耗煤量乘热值之和", "GJ"), _positive("mass", "全年入炉煤量", "t"),
    ), "GJ/t", lambda v: v["energy"] / v["mass"]),
    Formula("coal_annual_cc", "年单位热值含碳量（按月活动水平加权）", "5.2.2.3.2", (
        Field("carbon", "各月活动水平乘对应月单位热值含碳量之和", "tC"),
        _positive("energy", "各月活动水平合计", "GJ"),
    ), "tC/GJ", lambda v: v["carbon"] / v["energy"]),
    Formula("coal_oxidation", "由灰渣反算燃煤年氧化率", "5.2.2.3.3 式（6）", (
        _positive("quantity", "年耗煤量", "t"), _positive("ncv", "年平均低位发热量", "GJ/t"),
        _positive("carbon_per_gj", "年单位热值含碳量", "tC/GJ"),
        Field("slag_t", "炉渣量", "t"), _percent("slag_pct", "炉渣平均含碳量"),
        Field("fly_ash_t", "飞灰量", "t"), _percent("fly_ash_pct", "飞灰平均含碳量"),
        Field("collection_pct", "平均除尘效率", "%", maximum="100", exclusive_minimum=True),
    ), "%", _coal_oxidation),
    _desulfurization("5.2.3 式（7）～（9）"),
    _quantity_factor("bought_power", "购入电力", "5.2.4 式（10）", "购入电量", "MWh", "适用区域电网供电因子"),
)


def _remaining_pct(*percentages):
    return _nonnegative_difference(100 - sum(percentages), "选定组分的百分数之和超过 100%。")


def _pfc(production, cf4, c2f6, cf4_gwp, c2f6_gwp):
    # The factors are kg of each gas per tonne Al. Divide by 1000 only once.
    return production * (cf4 * cf4_gwp + c2f6 * c2f6_gwp) / 1000


def _pfc_slope(v):
    cf4 = Decimal("0.104") * v["aem"]
    return _pfc(v["aluminium_t"], cf4, Decimal("0.057") * cf4, v["cf4_gwp"], v["c2f6_gwp"])


def _anode_calcination(v):
    feed = v["raw_t"] * _remaining_pct(v["water_pct"], v["volatile_pct"], v["sulfur_pct"]) / 100
    product = (v["good_t"] + v["offspec_t"] + v["dust_t"]) * (100 - v["product_sulfur_pct"]) / 100
    return _carbon_to_co2(feed - product) + v["raw_t"] * Decimal("0.035") * 44 / 16


_AL_METAL = Field("aluminium_t", "电解铝产量", "t")
_GWP = (_positive("cf4_gwp", "CF₄ 全球增温潜势", "tCO₂e/tCF₄"),
        _positive("c2f6_gwp", "C₂F₆ 全球增温潜势", "tCO₂e/tC₂F₆"))

ALUMINIUM = _fuels("6.2.2 式（2）") + _energy("6.2.4 式（9）～（12）") + (
    Formula("anode_consumption", "电解阳极净消耗", "6.2.3.1 式（3）", (
        _AL_METAL, Field("anode_per_t", "吨铝净耗阳极", "t阳极/t铝"),
        _percent("sulfur_pct", "阳极硫分"), _percent("ash_pct", "阳极灰分"),
    ), TONNES_CO2, lambda v: _carbon_to_co2(v["aluminium_t"] * v["anode_per_t"]
                                             * _remaining_pct(v["sulfur_pct"], v["ash_pct"]) / 100)),
    _quantity_factor("carbonate", "碳酸盐分解（单品种）", "6.2.3.2 式（4）", "该种碳酸盐消耗量", "t"),
    _purity_factor("urea", "尿素脱硝", "6.2.3.3 式（5）", "尿素或尿素溶液使用量"),
    Formula("pfc_measured", "阳极效应（已确定两种气体因子）", "6.2.3.4 式（6）", (
        _AL_METAL, Field("cf4_kg_per_t", "四氟化碳排放因子", "kgCF₄/t铝"),
        Field("c2f6_kg_per_t", "六氟化二碳排放因子", "kgC₂F₆/t铝"), *_GWP,
    ), TONNES_CO2E, lambda v: _pfc(v["aluminium_t"], v["cf4_kg_per_t"], v["c2f6_kg_per_t"],
                                    v["cf4_gwp"], v["c2f6_gwp"])),
    Formula("pfc_slope", "阳极效应（斜率法）", "6.2.3.4～6.2.3.5 式（6）～（8）", (
        _AL_METAL, Field("aem", "平均每天每台槽阳极效应持续时间", "min"), *_GWP,
    ), TONNES_CO2E, _pfc_slope),
    Formula("anode_calcination", "预焙阳极生产：石油焦煅烧", "附录 F 式（F.2）", (
        Field("raw_t", "石油焦使用量", "t"), _percent("water_pct", "石油焦含水量"),
        _percent("volatile_pct", "石油焦挥发份"), _percent("sulfur_pct", "石油焦硫含量"),
        Field("good_t", "合格煅后焦", "t"), Field("offspec_t", "不合格煅后焦", "t"),
        Field("dust_t", "焦炭粉尘排放量", "t"), _percent("product_sulfur_pct", "煅后焦硫含量"),
    ), TONNES_CO2, _anode_calcination),
    Formula("pitch_volatile", "预焙阳极生产：煤沥青挥发分燃烧", "附录 F 式（F.3）", (
        Field("green_t", "生阳极装炉质量", "t"), _percent("hydrogen_pct", "生阳极氢含量"),
        Field("baked_t", "预焙阳极产量", "t"), Field("tar_t", "收集的废焦油量", "t"),
    ), TONNES_CO2, lambda v: _carbon_to_co2(v["green_t"] * (100 - v["hydrogen_pct"]) / 100
                                             - v["baked_t"] - v["tar_t"])),
    Formula("packing_loss", "预焙阳极生产：焙烧填充料烧损", "附录 F 式（F.4）", (
        Field("packing_t", "填充料消耗量", "t"), _percent("sulfur_pct", "填充料硫含量"),
        _percent("ash_pct", "填充料灰分"),
    ), TONNES_CO2, lambda v: _carbon_to_co2(v["packing_t"] * _remaining_pct(v["sulfur_pct"], v["ash_pct"]) / 100)),
    Formula("baking_balance", "预焙阳极焙烧：质量守恒法（与分项法择一）", "附录 F 式（F.5）", (
        Field("green_t", "生阳极装炉质量", "t"), _percent("green_carbon_pct", "生阳极碳含量"),
        Field("packing_t", "填充料消耗量", "t"), _percent("packing_carbon_pct", "填充料碳含量"),
        Field("baked_t", "预焙阳极总产量", "t"), _percent("baked_carbon_pct", "预焙阳极碳含量"),
        Field("residue_t", "碳副产品及碳残渣废料总量", "t"),
    ), TONNES_CO2, lambda v: _carbon_to_co2((v["green_t"] * v["green_carbon_pct"]
                + v["packing_t"] * v["packing_carbon_pct"] - v["baked_t"] * v["baked_carbon_pct"]) / 100
                - v["residue_t"])),
)



def _stock_consumed(key, title, unit):
    return Formula(key, title, "5.2.2.2 式（4）；5.2.3.2", (
        Field("purchased", "购入量", unit), Field("opening", "期初库存", unit),
        Field("closing", "期末库存", unit), Field("other", "用于钢铁生产以外的消耗", unit),
        Field("sold", "外销量", unit),
    ), unit, lambda v: _nonnegative_difference(v["purchased"] + v["opening"] - v["closing"] - v["other"] - v["sold"],
                                                "库存平衡推算的消耗量为负，请核对库存、耗用和外销。"))


def _process_fuel_carbon(key, title, unit):
    return Formula(key, title, "规范性附录 C 式（C.1）", (
        Field("quantity", "该工序的单向跨界流量", unit), Field("ncv", "收到基低位发热量", f"GJ/{unit}"),
        Field("carbon_per_gj", "单位热值含碳量", "tC/GJ"),
    ), "tC", lambda v: v["quantity"] * v["ncv"] * v["carbon_per_gj"])


STEEL = _fuels("5.2.2 式（2）～（5）") + _energy("5.2.4～5.2.5 式（10）～（13）") + thermal_quantities("5.2.5 式（14）（15）") + (
    _stock_consumed("fuel_consumption", "固液燃料耗用量（库存平衡）", "t"),
    _stock_consumed("gas_consumption", "气体燃料耗用量（库存平衡）", GAS),
    Formula("solid_product", "固碳产品产量（销售与库存）", "5.2.6 式（17）", (
        Field("sold", "产品销售量", "t"), Field("opening", "期初产品库存", "t"),
        Field("closing", "期末产品库存", "t"),
    ), "t", lambda v: _nonnegative_difference(v["sold"] + v["closing"] - v["opening"],
                                               "推算的产品产量为负，请核对销售及库存。")),
    _quantity_factor("stored_carbon", "固碳产品隐含排放（扣减额）", "5.2.6 式（16）", "该产品产量", "t", "产品固碳因子"),
    _purity_factor("flux", "单种碳酸盐熔剂", "5.2.3.1.2 式（7）", "熔剂实际消耗量"),
    _quantity_factor("electrode", "电炉及精炼用电极消耗（归属明确部分）", "5.2.3.1.3 式（8）", "电极实际消耗量", "t"),
    _quantity_factor("purchased_carbon_material", "外购含碳原料（暂不含归属有疑义的电极）", "5.2.3.1.4 式（9）",
                     "单种外购原料购入量", "t"),
    _process_fuel_carbon("process_solid_carbon", "工序固液燃料输入或输出含碳量", "t"),
    _process_fuel_carbon("process_gas_carbon", "工序气体燃料输入或输出含碳量", GAS),
    Formula("process_balance", "主要工序化石燃料输入输出差", "规范性附录 C 式（C.1）", (
        Field("input_carbon", "该工序各输入燃料所含碳量合计", "tC"),
        Field("output_carbon", "该工序各输出燃料所含碳量合计", "tC"),
    ), TONNES_CO2, lambda v: _carbon_to_co2(v["input_carbon"] - v["output_carbon"])),
    _fuel("process_power_solid", "掺烧自产二次能源发电：单种固液燃料", "规范性附录 C 式（C.2）", "t"),
    _fuel("process_power_gas", "掺烧自产二次能源发电：单种气体燃料", "规范性附录 C 式（C.2）", GAS),
)


# Chapter 5 labels the enterprise quantities as tonnes CO₂e; Annex C reports its
# process fuel balance and generation as tonnes CO₂. The factor units remain tCO₂/unit.
_STEEL_ENTERPRISE_CO2E = {
    "fuel_solid", "fuel_gas", "bought_power", "sold_power", "bought_heat", "sold_heat",
    "stored_carbon", "flux", "electrode", "purchased_carbon_material",
}
STEEL = tuple(replace(rule, unit=TONNES_CO2E) if rule.key in _STEEL_ENTERPRISE_CO2E else rule for rule in STEEL)


def _production_net_power(key, recovered_key, recovered_label, production):
    return Formula(key, f"{production}生产净耗电量", "6.3.4.1 式（16）", (
        Field("consumed", f"{production}生产消耗电量", "MWh"),
        Field(recovered_key, recovered_label, "MWh"),
        Field("direct_renewable", f"企业边界内可再生能源直供并由{production}生产消耗", "MWh"),
    ), "MWh", lambda v: _nonnegative_difference(v["consumed"] - v[recovered_key] - v["direct_renewable"],
                                                 "扣减电量超过生产耗电，请核对计量边界及是否重复扣除。"))


def _allocate(v, total, part, denominator):
    if v[part] > v[denominator]:
        raise ValueError("分项用量超过分摊母项，请核对同一期间与计量边界。")
    return v[total] * v[part] / v[denominator]


_ALLOCATED_POWER = Formula("allocated_power", "无法分表计量的分类型电量分摊", "6.3.4.2", (
    Field("enterprise_source", "全厂该类型耗电量", "MWh"), Field("production_power", "生产范围总耗电量", "MWh"),
    _positive("enterprise_power", "全厂总耗电量", "MWh"),
), "MWh", lambda v: _allocate(v, "enterprise_source", "production_power", "enterprise_power"))


GLASS = _fuels("6.2.2 式（2）～（4）；6.3.2") + _energy("6.2.4 式（7）～（10）") + (
    Formula("carbon_powder", "配料碳粉氧化", "6.2.3.1 式（5）", (
        Field("quantity", "配料碳粉消耗量", "t"), _percent("carbon_pct", "碳粉含碳量"),
    ), TONNES_CO2, lambda v: _carbon_to_co2(v["quantity"] * v["carbon_pct"] / 100)),
    Formula("carbonate_component", "单种矿石中单一碳酸盐组分分解", "6.2.3.1 式（6）", (
        Field("ore_t", "该矿石消耗量", "t"), _percent("component_pct", "该碳酸盐占矿石的质量分数"),
        Field("factor", "该矿物组分分解因子", "tCO₂/t"), _percent("calcined_pct", "该组分煅烧比例"),
    ), TONNES_CO2, lambda v: v["ore_t"] * v["component_pct"] * v["factor"] * v["calcined_pct"] / 10000),
    _production_net_power("production_net_power", "supplied_waste_heat", "余热电站供电量（已扣电站自用）", "平板玻璃"),
    _ALLOCATED_POWER,
)


def _clinker_process(v):
    cao = v["clinker_t"] * v["cao_pct"] / 100 - v["alternative_cao_t"]
    mgo = v["clinker_t"] * v["mgo_pct"] / 100 - v["alternative_mgo_t"]
    if min(cao, mgo) < 0:
        raise ValueError("替代原料贡献的氧化物超过熟料内该氧化物总量，请核对质量和含量。")
    return cao * 44 / 56 + mgo * 44 / 40


CEMENT = _fuels("6.2.2 式（2）～（4）；6.3.2") + _energy("6.2.4 式（8）～（11）") + (
    Formula("clinker_produced", "熟料产量校核（消耗、出厂与库存）", "6.2.3.2", (
        Field("used", "熟料消耗量", "t"), Field("dispatched", "出厂熟料量", "t"),
        Field("opening", "期初熟料库存", "t"), Field("closing", "期末熟料库存", "t"),
    ), "t", lambda v: _nonnegative_difference(v["used"] + v["dispatched"] + v["closing"] - v["opening"],
                                               "熟料平衡推算产量为负，请核对库存和消耗。")),
    Formula("silo_allocation", "共库熟料按各线生料消耗分摊", "6.2.3.2", (
        Field("clinker_t", "同一共库范围熟料总产量", "t"), Field("line_meal_t", "本线生料消耗量", "t"),
        _positive("all_meal_t", "共库各线生料总消耗量", "t"),
    ), "t", lambda v: _allocate(v, "clinker_t", "line_meal_t", "all_meal_t")),
    Formula("alternative_oxide", "替代原料贡献的单种氧化物质量", "6.2.3.1 式（6）（7）；6.2.3.2", (
        Field("quantity", "该非碳酸盐替代原料消耗量", "t"), _percent("oxide_pct", "该原料的 CaO 或 MgO 含量"),
    ), "t", lambda v: v["quantity"] * v["oxide_pct"] / 100),
    Formula("clinker_process", "熟料煅烧过程排放", "6.2.3.1 式（5）～（7）；6.3.3", (
        Field("clinker_t", "熟料产量", "t"), _percent("cao_pct", "熟料 CaO 含量"),
        _percent("mgo_pct", "熟料 MgO 含量"), Field("alternative_cao_t", "全部非碳酸盐来源 CaO 质量", "t"),
        Field("alternative_mgo_t", "全部非碳酸盐来源 MgO 质量", "t"),
    ), TONNES_CO2, _clinker_process),
    Formula("alternative_fuel_heat", "替代燃料和协同处置废弃物（按热量）", "附录 E 式（E.1）", (
        Field("quantity", "实际燃烧用量", "t"),
        Field("ncv", "加权平均低位发热量", "GJ/t"),
        Field("factor", "单位热值碳排放因子", "tCO₂/GJ"),
        _percent("non_biogenic_pct", "非生物质碳含量"),
    ), TONNES_CO2, lambda v: v["quantity"] * v["ncv"] * v["factor"] * v["non_biogenic_pct"] / 100),
    Formula("alternative_fuel_mass", "替代燃料和协同处置废弃物（按质量）", "附录 E 式（E.2）", (
        Field("quantity", "实际燃烧用量", "t"),
        Field("factor", "单位质量碳排放因子", "tCO₂/t"),
        _percent("non_biogenic_pct", "非生物质碳含量"),
    ), TONNES_CO2, lambda v: v["quantity"] * v["factor"] * v["non_biogenic_pct"] / 100),
    _production_net_power("production_net_power", "generated_waste_heat", "余热电站发电量", "熟料"),
    _ALLOCATED_POWER,
)


def _coke_combusted(key, title, clause, unit):
    return Formula(key, title, clause, (
        Field("quantity", "该燃料用量", unit),
        Field("carbon_per_unit", "单位燃料含碳量", f"tC/{unit}", maximum="1" if unit == "t" else None),
        _percent("oxidation_pct", "碳氧化率"),
    ), TONNES_CO2, lambda v: _carbon_to_co2(v["quantity"] * v["carbon_per_unit"] * v["oxidation_pct"] / 100))


def _material_carbon(key, title, unit):
    return Formula(key, title, "6.2.2.3 式（4）；6.2.3.2 式（9）", (
        Field("quantity", "物料量", unit),
        Field("carbon_per_unit", "单位物料含碳量", f"tC/{unit}", maximum="1" if unit == "t" else None),
    ), "tC", lambda v: v["quantity"] * v["carbon_per_unit"])


def _gas_component(v):
    if v["atoms"] != v["atoms"].to_integral_value():
        raise ValueError("组分分子式的碳原子个数须为整数。")
    return 12 * v["atoms"] * v["mole_pct"] * 10 / 100 / Decimal("22.4")


def _carbon_from_heat(key, title, unit):
    return Formula(key, title, "6.2.2.6.1 式（7）", (
        Field("ncv", "低位发热量", f"GJ/{unit}"), Field("carbon_per_gj", "单位热值含碳量", "tC/GJ"),
    ), f"tC/{unit}", lambda v: v["ncv"] * v["carbon_per_gj"])


COKE = _energy("6.2.5.1 式（13）～（16）", oil=True) + thermal_quantities("6.2.5.2 式（17）（18）") + (
    _coke_combusted("oven_gas", "常规或半焦炉燃烧室气体", "6.2.2.2 式（3）", GAS),
    _coke_combusted("other_solid", "其他设备燃烧或余热锅炉补燃（固液）", "6.2.2.4 式（5）", "t"),
    _coke_combusted("other_gas", "其他设备燃烧或余热锅炉补燃（气体）", "6.2.2.4 式（5）", GAS),
    _material_carbon("carbon_solid", "焦化物料所含碳量（固液）", "t"),
    _material_carbon("carbon_gas", "焦化物料所含碳量（标况气体）", GAS),
    Formula("recovery_oven", "热回收焦炉本体燃烧", "6.2.2.3 式（4）", (
        Field("feed_carbon", "投入该炉的炼焦原料总碳量", "tC"), Field("coke_carbon", "该炉焦炭产品总碳量", "tC"),
    ), TONNES_CO2, lambda v: _carbon_to_co2(v["feed_carbon"] - v["coke_carbon"])),
    Formula("regular_coking", "常规或半焦炉炼焦过程", "6.2.3.2 式（9）", (
        Field("feed_carbon", "炼焦原料总碳量", "tC"), Field("coke_carbon", "产出焦炭总碳量", "tC"),
        Field("recovered_gas_carbon", "净化回收煤气总碳量（含回炉部分）", "tC"),
        Field("byproduct_carbon", "除焦炭和回收煤气以外副产品总碳量", "tC"),
    ), TONNES_CO2, lambda v: _carbon_to_co2(v["feed_carbon"] - v["coke_carbon"] - v["recovered_gas_carbon"]
                                             - v["byproduct_carbon"])),
    Formula("gas_component", "单个气体组分对含碳量的贡献（0 ℃ 标况）", "6.2.2.6.1 式（6）", (
        Field("atoms", "该组分每分子碳原子个数", "个"), _percent("mole_pct", "该组分摩尔分数"),
    ), "tC/万Nm³", _gas_component),
    _carbon_from_heat("solid_carbon_from_heat", "由热值求固液燃料含碳量", "t"),
    _carbon_from_heat("gas_carbon_from_heat", "由热值求气体燃料含碳量", GAS),
    _desulfurization("6.2.3.3 式（10）"),
    Formula("recovered_gas", "回收自用 CO₂（气态扣减额）", "3.7、6.2.4.1 式（11）", (
        Field("quantity", "符合边界条件的气体标况体积", GAS), _percent("purity_pct", "CO₂ 体积分数"),
    ), TONNES_CO2, lambda v: v["quantity"] * v["purity_pct"] * Decimal("19.77") / 100),
    Formula("recovered_liquid", "回收自用 CO₂（液态扣减额）", "3.7、6.2.4.1 式（12）", (
        Field("quantity", "符合边界条件的液体质量", "t"), _percent("purity_pct", "CO₂ 质量分数"),
    ), TONNES_CO2, lambda v: v["quantity"] * v["purity_pct"] / 100),
)


SILICON = _fuels("5.2.2 式（2）～（4）") + _energy("5.2.4.1 式（10）～（13）") + thermal_quantities("5.2.4.2 式（14）（15）") + (
    _quantity_factor("reductant", "单种还原剂（已采用排放因子）", "5.2.3.1 式（6）", "用于还原的消耗量", "t"),
    Formula("reductant_measured", "单种还原剂（实测含碳量）", "5.2.3.3；式（6）", (
        Field("quantity", "用于还原的消耗量", "t"), _percent("carbon_pct", "还原剂实测含碳量"),
    ), TONNES_CO2, lambda v: _carbon_to_co2(v["quantity"] * v["carbon_pct"] / 100)),
    _quantity_factor("electrode", "电极消耗", "5.2.3.1 式（7）", "电极消耗量", "t"),
    _purity_factor("carbonate", "单种碳酸盐分解及反应", "5.2.3.1 式（8）", "该种碳酸盐消耗量"),
    _purity_factor("urea", "尿素脱硝", "5.2.3.1 式（9）", "尿素或尿素溶液使用量"),
)


FORMULAS = {
    "gbt_32151_1_2015": POWER,
    "gbt_32151_4_2026": ALUMINIUM,
    "gbt_32151_5_2026": STEEL,
    "gbt_32151_7_2023": GLASS,
    "gbt_32151_8_2023": CEMENT,
    "gbt_32151_13_2023": COKE,
    "gbt_32151_41_2024": SILICON,
}
