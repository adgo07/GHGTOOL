"""Formula constructors for approved annual fuel and energy boundaries."""
from decimal import Decimal

from .industry_formula import Field, Formula
from .industry_thermal import thermal_quantities

CO2 = "tCO₂"
EQ = "tCO₂e"
NORMAL_GAS = "万Nm³"
CO2_GWP = Decimal("1")  # GWP of the reference gas, tCO₂e/tCO₂.


def pct(key, title):
    return Field(key, title, "%", maximum="100")


def carbon_dioxide(carbon):
    return carbon * 44 / 12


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


def building_energy_only(*, exports):
    numbers = (5, 6, 9, 10) if exports else (5, 6)
    return (*fuels("6.2 式（2）～（4）"), *energy_flows(numbers),
            *heat_amounts(7, 8), aggregate(CO2, (), exported=exports))
