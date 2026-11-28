"""采用 20 ℃ 给水基准的行业热量换算，共用炭素已批准的 IF97 状态求值。"""
from decimal import Decimal

from packages.standards.carbon_material import SteamKind
from packages.standards.carbon_material_steam_if97 import evaluate_if97_steam
from packages.standards.industry_formula import POLICY, Field, Formula


def _steam_heat(mass, enthalpy):
    if enthalpy < Decimal("83.74"):
        raise ValueError("蒸汽焓应不低于给水参考焓 83.74 kJ/kg。")
    return mass * (enthalpy - Decimal("83.74")) / 1000


def steam_heat_with_state(values, steam_kind):
    steam = evaluate_if97_steam(
        steam_kind=steam_kind, pressure_mpa=values["pressure"], temperature_c=values.get("temperature"),
        policy=POLICY, numeric_profile_id="GHGTOOL_CARBON_DECIMAL40_CURRENT",
    )
    return _steam_heat(values["quantity"], steam.enthalpy_kj_per_kg), steam


def thermal_quantities(clause):
    mass = Field("quantity", "蒸汽质量", "t")
    pressure = Field("pressure", "蒸汽绝对压力", "MPa", exclusive_minimum=True)
    return (
        Formula("hot_water", "热水质量折热量（20 ℃ 基准）", clause, (
            Field("quantity", "热水质量", "t"), Field("temperature", "热水温度", "℃", minimum="20"),
        ), "GJ", lambda v: v["quantity"] * (v["temperature"] - 20) * Decimal("4.1868") / 1000),
        Formula("steam_known", "已知蒸汽焓折热量", clause, (
            mass, Field("enthalpy", "蒸汽比焓", "kJ/kg", minimum="83.74"),
        ), "GJ", lambda v: _steam_heat(v["quantity"], v["enthalpy"])),
        Formula("steam_saturated", "干饱和蒸汽折热量（IF97）", clause, (mass, pressure), "GJ",
                lambda v: steam_heat_with_state(v, SteamKind.SATURATED)[0]),
        Formula("steam_superheated", "过热蒸汽折热量（IF97）", clause, (
            mass, pressure, Field("temperature", "蒸汽温度", "℃", minimum=None),
        ), "GJ", lambda v: steam_heat_with_state(v, SteamKind.SUPERHEATED)[0]),
    )
