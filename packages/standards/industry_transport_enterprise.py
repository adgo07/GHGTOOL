"""GB/T 32151.27—2024 enterprise calculation for a confirmed land-transport boundary."""
from collections.abc import Mapping, Sequence
from .industry_output_identity import line_key
from decimal import Context, Decimal, localcontext
import unicodedata

from packages.standards.industry_formula import POLICY, Field, Formula
from packages.standards.industry_regional import TRANSPORT
from packages.standards.industry_enterprise_inputs import (
    validate_disclosures, blank as _blank, choice_list as _choice_list, evaluate_activity, year_number as _year, yes_no as _yes_no,
)


STANDARD_ID = "gbt_32151_27_2024"
ALGORITHM_VERSION = "land-transport-enterprise-1.0"
SOURCE_LABELS = {
    "mobile_fuel": "移动源燃料", "stationary_fuel": "固定源燃料", "road_scr": "道路车辆尿素",
    "purchased_power": "购入电力", "purchased_heat": "购入热力",
    "exported_power": "输出电力", "exported_heat": "输出热力",
}
MODE_LABELS = {
    "road_freight": "道路货运", "road_passenger": "道路客运", "public_bus": "城市公共汽电车",
    "taxi": "出租汽车", "urban_rail": "城市轨道", "rail": "铁路",
}
ROAD_MODES = frozenset(("road_freight", "road_passenger", "public_bus", "taxi"))
DEDUCTIONS = frozenset(("exported_power", "exported_heat"))
FUEL_SOURCES = frozenset(("mobile_fuel", "stationary_fuel"))
REFERENCE = {formula.key: formula for formula in TRANSPORT}
CO2 = "tCO₂"
FUEL_FACTOR = Field("factor", "该种化石燃料排放因子", "tCO₂/GJ")
MASS_LHV = Field("lhv", "化石部分的平均低位发热量", "GJ/t")
GAS_LHV = Field("lhv", "化石部分在同一标准状态的平均低位发热量", "GJ/万 m³")


def _chain_fuel(method, title, first, lhv_field):
    """Convert a verified estimate of physical fuel to energy, then emissions."""
    quantity = REFERENCE[first]
    def calculate(v):
        physical = quantity.evaluate(v)
        return physical * v["lhv"] * v["factor"]
    return Formula(method, title, quantity.clause + "、式（3）（4）",
                   quantity.fields + (lhv_field, FUEL_FACTOR), CO2, calculate)


def _mixed_fuel(method, label, quantity, lhv):
    return Formula(method, label, "5.2.2.2.2、式（3）（4）",
                   (quantity, Field("fossil_pct", "化石部分占比（与该计量单位同口径）", "%", maximum="100"),
                    lhv, FUEL_FACTOR), CO2,
                   lambda v: v[quantity.key] * v["fossil_pct"] / 100 * v["lhv"] * v["factor"])


def _direct_fuel(method, title, reference):
    original = REFERENCE[reference]
    return Formula(method, title, "5.2.2.2.2、式（3）（4）",
                   original.fields + (FUEL_FACTOR,), CO2, lambda v: original.evaluate(v) * v["factor"])


BASIC_FUEL = (
    _direct_fuel("measured_mass", "实物量法 · 固体或液体", "solid_liquid_fuel_energy"),
    _direct_fuel("measured_gas", "实物量法 · 气体", "gaseous_fuel_energy"),
    _chain_fuel("solid_liquid_stock", "购销存法 · 固体或液体", "fuel_stocks", MASS_LHV),
    _chain_fuel("gas_stock", "购销存法 · 气体", "gas_stocks", GAS_LHV),
    _mixed_fuel("mixed_mass", "混合燃料 · 质量", Field("mass", "混合燃料净用量", "t"), MASS_LHV),
    _mixed_fuel("mixed_gas", "混合燃料 · 气体体积", Field("volume", "混合燃气净用量", "万 m³"), GAS_LHV),
    Formula("pure_biomass", "纯生物质 · 排除燃烧排放", "5.2.2.2.2", (), CO2, lambda _: Decimal(0)),
)
# Estimates are conditional alternatives to measured fuel for the *same* activity.
ESTIMATES = {
    "passenger_turnover_liquid": ({"road_passenger"}, MASS_LHV),
    "passenger_turnover_gas": ({"road_passenger"}, GAS_LHV),
    "freight_turnover_liquid": ({"road_freight"}, MASS_LHV),
    "freight_turnover_gas": ({"road_freight"}, GAS_LHV),
    "fleet_distance_liquid": ({"taxi", "public_bus"}, MASS_LHV),
    "fleet_distance_gas": ({"taxi", "public_bus"}, GAS_LHV),
}
ESTIMATED_FUEL = {
    key: _chain_fuel(key, "缺少实测能耗 · " + REFERENCE[key].title, key, lhv)
    for key, (_, lhv) in ESTIMATES.items()
}


def _energy_routes(source):
    reference = REFERENCE[source]
    measured = Formula("metered", reference.title + "（计量或结算）", reference.clause,
                       reference.fields, CO2, reference.evaluate)
    if source not in ("purchased_heat", "exported_heat"):
        return (measured,)
    quantity_methods = ("hot_water", "steam_known", "steam_saturated", "steam_superheated")
    heat_factor = reference.fields[1]
    def heat_route(key):
        q = REFERENCE[key]
        return Formula(key, q.title, q.clause + "、" + reference.clause, q.fields + (heat_factor,), CO2,
                       lambda v: q.evaluate(v) * v["factor"])
    return (measured,) + tuple(heat_route(key) for key in quantity_methods)


ENERGY = {s: _energy_routes(s) for s in SOURCE_LABELS if s not in FUEL_SOURCES and s != "road_scr"}


def methods_for(source: str, modes: Sequence[str]) -> tuple[Formula, ...]:
    if source not in SOURCE_LABELS:
        raise ValueError("请选择本标准的排放源。")
    if source == "mobile_fuel":
        return BASIC_FUEL + tuple(ESTIMATED_FUEL[k] for k, (allowed, _) in ESTIMATES.items() if allowed.intersection(modes))
    if source == "stationary_fuel":
        return BASIC_FUEL
    if source == "road_scr":
        return (REFERENCE["road_urea"],) if ROAD_MODES.intersection(modes) else ()
    return ENERGY[source]


def _review_boundary(payload):
    keys = {"year", "scope_confirmed", "has_other_standard_emissions", "transport_modes", "source_statuses", "rows"}
    if not isinstance(payload, Mapping) or keys.difference(payload) or set(payload) - keys - {"enterprise_name", "disclosures"}:
        raise ValueError("请完整填写年度、运输业务、核算边界、排放源状态和明细。")
    if payload["scope_confirmed"] is not True:
        raise ValueError("请确认已覆盖本报告主体的运营系统和直接服务的辅助、附属生产系统。")
    if payload["has_other_standard_emissions"] is not False:
        raise ValueError("请先按相应行业标准核算边界内的其他业务。单用陆运标准无法给出完整企业量。")
    modes = payload["transport_modes"]
    if (not isinstance(modes, (list, tuple)) or not modes or any(not isinstance(m, str) or m not in MODE_LABELS for m in modes)
            or len(set(modes)) != len(modes)):
        raise ValueError("请按实际业务选择本标准适用的运输类型，每种选择一次。")
    statuses = payload["source_statuses"]
    if (not isinstance(statuses, Mapping) or set(statuses) != set(SOURCE_LABELS)
            or any(state not in ("present", "absent") for state in statuses.values())):
        raise ValueError("请逐项确认移动源、固定源、道路车辆尿素和购入、输出电热的涉及情况。")
    if payload.get("enterprise_name") is not None and not isinstance(payload["enterprise_name"], str):
        raise ValueError("企业名称应为文本。")
    if not isinstance(payload["rows"], (list, tuple)):
        raise ValueError("请以逐条明细填列本期活动。")
    return _year(payload["year"])


PARAMETER_KEYS = frozenset(("factor", "lhv", "density", "fossil_pct", "intensity", "purity",
                            "enthalpy", "pressure", "temperature"))


def _activity_result(row, statuses, modes, seen):
    if not isinstance(row, Mapping) or set(row) != {"activity_id", "source", "method", "values"}:
        raise ValueError("明细须指定活动、排放源、取数方法和数值。")
    activity = row["activity_id"]
    if not isinstance(activity, str) or not activity.strip():
        raise ValueError("请填写能区分本期同一笔活动的名称，例如“北区货车队柴油”。")
    identity = unicodedata.normalize("NFKC", activity.strip()).casefold()
    if identity in seen:
        raise ValueError(f"活动“{activity.strip()}”重复。每笔燃料消耗只能选择一种取数方法。")
    seen.add(identity)
    source, method, values = row["source"], row["method"], row["values"]
    if not isinstance(source, str) or statuses.get(source) != "present":
        raise ValueError("明细的排放源与边界申报不一致，请核对清单。")
    if not isinstance(method, str) or not isinstance(values, Mapping):
        raise ValueError("请为每一条活动选择取数方法并填写相应字段。")
    op = next((f for f in methods_for(source, modes) if f.key == method), None)
    if op is None:
        raise ValueError(f"“{activity.strip()}”的取数方法不适用于所选运输业务或排放源。")
    try:
        amount, steam = evaluate_activity(op, values, next((f for f in ENERGY.get(source, ()) if f.key == "steam_known"), None))
    except ValueError as exc:
        raise ValueError(f"“{activity.strip()}”：{exc}") from exc
    if source in DEDUCTIONS:
        amount = -amount
    line = {"label": f"{SOURCE_LABELS[source]} · {activity.strip()}", "activity_id": activity.strip(),
            "source": source, "source_key": source, "line_key": line_key(source, activity.strip()),
            "method": method, "clause": op.clause, "amount": str(amount),
            "gas_id": "CO2", "gas_mass_t": str(amount), "unit": "tCO₂"}
    parameters = [
        {"key": f.key, "label": f.label, "value": str(values[f.key]), "unit": f.unit,
         "activity_id": activity.strip(), "source": source, "method": method, "clause": op.clause}
        for f in op.fields if f.key in PARAMETER_KEYS
    ]
    if steam is not None:
        parameters.append(dict(steam, activity_id=activity.strip(), source=source, method=method, clause=op.clause))
    snapshot = {"activity_id": activity, "source": source, "method": method,
                "values": {k: str(v) if isinstance(v, Decimal) else v for k, v in values.items()}}
    return amount, line, parameters, snapshot


def calculate_transport_enterprise(payload: Mapping) -> dict:
    """Apply the full equation only after checking boundary and source coverage."""
    year = _review_boundary(payload)
    statuses = payload["source_statuses"]
    seen = set()
    lines, parameters, frozen_rows = [], [], []
    subtotals = dict.fromkeys(SOURCE_LABELS, Decimal(0))
    with localcontext(Context(prec=POLICY.precision, rounding=POLICY.rounding)):
        for row in payload["rows"]:
            amount, line, snapshots, frozen = _activity_result(row, statuses, payload["transport_modes"], seen)
            subtotals[row["source"]] += amount
            lines.append(line)
            parameters.extend(snapshots)
            frozen_rows.append(frozen)
        declared = {source for source, status in statuses.items() if status == "present"}
        missing = declared - {row["source"] for row in lines}
        if missing:
            labels = "、".join(SOURCE_LABELS[s] for s in SOURCE_LABELS if s in missing)
            raise ValueError(f"以下已涉及的排放源缺少明细：{labels}。")
        purchased_mwh = sum((POLICY.parse(r["values"]["energy"]) for r in frozen_rows
                            if r["source"] == "purchased_power"), Decimal(0))
        disclosures = validate_disclosures(payload.get("disclosures", []), ("green_power",), purchased_mwh)
        total = sum(subtotals.values(), Decimal(0))
        deductions = -sum((subtotals[s] for s in DEDUCTIONS), Decimal(0))
    frozen_input = dict(payload, rows=frozen_rows, source_statuses=dict(statuses),
                        transport_modes=list(payload["transport_modes"]))
    if "disclosures" in payload:
        frozen_input["disclosures"] = [{**row, "value": str(row["value"])} for row in payload["disclosures"]]
    warnings = []
    if year <= 2025:
        warnings.append("本标准自 2025 年 5 月 1 日实施，所选完整自然年含实施日前日期。")
    if total < 0:
        warnings.append("本期输出的电热扣减超过排放与购入合计，请核对实际购售方向和期间。")
    return {"standard_id": STANDARD_ID, "standard_version": "2024", "algorithm_version": ALGORITHM_VERSION,
            "year": year, "input_snapshot": frozen_input, "parameter_snapshots": parameters, "lines": lines,
            "source_totals": {s: str(v) for s, v in subtotals.items()}, "deduction_tco2e": str(deductions),
            "separate_information": disclosures, "total_unit": "tCO₂e", "total_tco2e": str(total), "warnings": warnings}

# Flat tables are an adapter for the desktop form. The structured contract above
# is also independently callable and remains the only source of the calculation.
ACTIVITY_COLUMN = ("activity_id", "活动明细（车队/站场、燃料或批次）", "")
SOURCE_COLUMN = ("source", "排放源（移动源燃料/固定源燃料）", "")
DIRECTION_COLUMN = ("direction", "流向（购入/输出）", "")
FORM_HEADERS = (
    ("transport_modes", "运输业务（道路货运、道路客运、城市公共汽电车、出租汽车、城市轨道、铁路，可多选）", "顿号分隔"),
    ("has_other_standard_emissions", "边界内有需要按其他行业标准核算的排放", "是/否"),
    ("absent_sources", "已确认不涉及的排放源（移动源燃料、固定源燃料、道路车辆尿素、购入电力、购入热力、输出电力、输出热力；全部涉及填“无”）", "顿号分隔"),
)


def _columns(op):
    return tuple((field.key, field.label, field.unit) for field in op.fields)


def _form_tables():
    tables = {}
    for op in BASIC_FUEL:
        tables[op.key] = (op.title, (ACTIVITY_COLUMN, SOURCE_COLUMN) + _columns(op))
    for op in ESTIMATED_FUEL.values():
        tables[op.key] = (op.title, (ACTIVITY_COLUMN,) + _columns(op))
    urea = REFERENCE["road_urea"]
    tables[urea.key] = (urea.title, (ACTIVITY_COLUMN,) + _columns(urea))
    for energy in ("power", "heat"):
        for op in ENERGY[f"purchased_{energy}"]:
            key = f"{energy}_{op.key}"
            title = "电力 · 计量" if energy == "power" else "热力 · " + ("计量热量" if op.key == "metered" else op.title)
            # The same table serves both directions. A purchased-energy label
            # in a shared column could otherwise silently invert an export.
            fields = tuple((f.key, "本方向电量" if f.key == "energy" and energy == "power"
                            else "本方向热量" if f.key == "energy" else f.label, f.unit)
                           for f in op.fields)
            tables[key] = (title, (ACTIVITY_COLUMN, DIRECTION_COLUMN) + fields)
    tables["disclosure__green_power"] = ("外购绿色电力（单列）", (("label", "明细名称", ""), ("value", "绿电量", "MWh")))
    return tables


FORM_SPEC = {"title": "陆上交通运输企业年度核算", "headers": FORM_HEADERS, "tables": _form_tables()}


def prepare_enterprise(header: dict, tables: dict[str, list[dict]]) -> dict:
    """Translate human-labelled rows without inferring no emissions from a blank."""
    modes = _choice_list(header.get("transport_modes"), MODE_LABELS, "运输业务")
    absent = _choice_list(header.get("absent_sources"), SOURCE_LABELS, "不涉及的排放源", allow_none=True)
    fuel_keys = {f.key for f in BASIC_FUEL}
    rows, disclosures = [], []
    for table_key, entries in tables.items():
        if table_key not in FORM_SPEC["tables"] or not isinstance(entries, (list, tuple)):
            raise ValueError("存在无法识别的活动明细表，请重新选择运输核算表。")
        for entry in entries:
            if not isinstance(entry, Mapping):
                raise ValueError("活动明细须按行填写。")
            if all(_blank(value) for value in entry.values()):
                continue
            if table_key == "disclosure__green_power":
                disclosures.append(dict(entry, kind="green_power"))
                continue
            values = dict(entry)
            activity = values.pop("activity_id", None)
            if table_key in fuel_keys:
                source = _choice_list(values.pop("source", None), {s: SOURCE_LABELS[s] for s in FUEL_SOURCES}, "燃料排放源")
                if len(source) != 1:
                    raise ValueError("同一条燃料活动只对应一个排放源。")
                source, method = source[0], table_key
            elif table_key in ESTIMATED_FUEL:
                source, method = "mobile_fuel", table_key
            elif table_key == "road_urea":
                source, method = "road_scr", table_key
            else:
                energy, method = table_key.split("_", 1)
                direction = values.pop("direction", None)
                if direction not in ("购入", "输出"):
                    raise ValueError("电热流向请填写“购入”或“输出”。")
                source = ("purchased_" if direction == "购入" else "exported_") + energy
            rows.append({"activity_id": activity, "source": source, "method": method, "values": values})
    # A source left off the exclusion list must have an actual row, even if zero.
    return {"year": _year(header.get("year")), "enterprise_name": header.get("enterprise_name") or "",
            "scope_confirmed": _yes_no(header.get("scope_confirmed"), "核算边界"),
            "has_other_standard_emissions": _yes_no(header.get("has_other_standard_emissions"), "边界内是否有其他标准的排放"),
            "transport_modes": modes,
            "source_statuses": {key: "absent" if key in absent else "present" for key in SOURCE_LABELS},
            "rows": rows, "disclosures": disclosures}
