"""GB/T 32151.2—2015 province-level grid enterprise, equations (1) through (5).

No mutable project state or storage dependency. Successful calculations return
only JSON-compatible values, suitable for freezing in an application record.
"""
from __future__ import annotations

from collections.abc import Mapping
from .industry_output_identity import line_key
from decimal import Context, Decimal, DecimalException, localcontext
from importlib.resources import files
import json
import re

from packages.standards.industry_energy import GRID
from packages.standards.industry_formula import POLICY

STANDARD_ID = "gbt_32151_2_2015"
STANDARD_VERSION = "2015"
ALGORITHM_VERSION = "GRID-2015-1"
NUMBER_PROFILE = "GHGTOOL_CARBON_DECIMAL40_CURRENT"
SF6_FORMULA, LOSS_FORMULA = GRID
POWER_FIELDS = LOSS_FORMULA.fields[:4]
EQUIPMENT_COLUMNS = (
    ("equipment", "设备名称或编号", ""),
    ("capacity_kg", "铭牌容量", "kg"),
    ("recovered_kg", "实际回收量", "kg"),
)
FORM_SPEC = {
    "title": "省级电网企业年度排放核算",
    "headers": (
        ("province", "省级电网边界", ""),
        *((field.key, field.label, field.unit) for field in POWER_FIELDS),
        ("electricity_factor", "所在区域年平均供电排放因子", "tCO₂e/MWh"),
        ("factor_source", "因子来源（选填）", ""),
    ),
    "tables": {
        "repairs": ("六氟化硫设备检修", EQUIPMENT_COLUMNS),
        "retirements": ("六氟化硫设备退役", EQUIPMENT_COLUMNS),
    },
}
KINDS = {"repairs": "REPAIR", "retirements": "RETIREMENT"}


def _text(value, label, *, optional=False):
    if optional and value is None:
        return ""
    if not isinstance(value, str) or (not optional and not value.strip()):
        raise ValueError(f"请填写有效的{label}。")
    return value.strip()


def _record(value, label):
    if not isinstance(value, Mapping):
        raise ValueError(f"请核对{label}的格式。")
    return value


def _expect_keys(row, allowed, label):
    if set(row) - set(allowed):
        raise ValueError(f"{label}含有本标准未定义的字段，请核对所选方法。")


def _decimal_text(value):
    # Exponents in internal Decimal representations need not enter JSON.
    return format(value, "f")


def _standard_parameters():
    asset = json.loads(files("packages.standards").joinpath("grid_2015_parameters.json").read_text(encoding="utf-8"))
    if asset["standard_id"] != STANDARD_ID:
        raise ValueError("电网标准的表征因子资料与当前标准不符。")
    rows = [
        {**row, "source": asset["source"], "version": asset["asset_version"], "official_url": asset["official_url"]}
        for row in asset["parameters"]
    ]
    values = {row["key"]: POLICY.parse(row["value"]) for row in rows}
    if set(values) != {"sf6_gwp", "co2_gwp"} or values["sf6_gwp"] <= 0 or values["co2_gwp"] != 1:
        raise ValueError("电网标准规定的表征因子缺失或无效。")
    return rows, values


def prepare_enterprise(header: Mapping, tables: Mapping) -> dict:
    """Convert common desktop/Excel cells to the versioned domain payload."""
    header = _record(header, "电网企业表头")
    _expect_keys(header, {"year","enterprise_name","scope_confirmed","factor_version","factor_location",
                          *(key for key,_,_ in FORM_SPEC["headers"])}, "电网表头")
    tables = _record(tables, "电网设备明细")
    if set(tables) - set(KINDS):
        raise ValueError("电网业务只接受检修及退役两张明细表。")
    events = []
    for table, kind in KINDS.items():
        rows = tables.get(table, [])
        if not isinstance(rows, list):
            raise ValueError("检修和退役明细应逐行填写。")
        for index, item in enumerate(rows, 1):
            item = _record(item, "设备行")
            if set(item) - {"equipment", "capacity_kg", "recovered_kg", "event_id"}:
                raise ValueError("设备行含有本标准没有的列。")
            event_id = item.get("event_id", f"{kind}-{index}")
            events.append({**item, "event_id": event_id, "kind": kind})
    return {
        "year": header.get("year"), "province": header.get("province"),
        "enterprise_name": header.get("enterprise_name", ""),
        "scope_confirmed": header.get("scope_confirmed"),
        **{field.key: header.get(field.key) for field in POWER_FIELDS},
        "electricity_factor": {
            "value": header.get("electricity_factor"), "source": header.get("factor_source", ""),
            "version": header.get("factor_version", ""), "location": header.get("factor_location", ""),
        },
        "sf6_events": events,
        "no_sf6_events": header.get("scope_confirmed") is True and not events,
    }


def _checked_events(raw, empty, warnings):
    if not isinstance(raw, list) or type(empty) is not bool:
        raise ValueError("请逐行填写检修及退役事件，或明确确认年度无相关事件。")
    if empty != (len(raw) == 0):
        raise ValueError("设备事件与年度无事件确认不一致。")
    checked = []
    event_ids = set()
    released = {"REPAIR": Decimal(0), "RETIREMENT": Decimal(0)}
    audit = []
    for index, item in enumerate(raw, 1):
        row = _record(item, f"第{index}条设备事件")
        _expect_keys(row, ("event_id","kind","equipment","capacity_kg","recovered_kg"),"设备事件")
        event_id = _text(row.get("event_id"), f"第{index}条事件标识")
        if event_id in event_ids:
            raise ValueError(f"第{index}条设备事件与已有事件标识重复。")
        event_ids.add(event_id)
        kind = _text(row.get("kind"), f"第{index}条事件类型")
        if kind not in released:
            raise ValueError(f"第{index}条设备事件应选择检修或退役。")
        equipment = _text(row.get("equipment"), f"第{index}条设备名称或编号")
        capacity = SF6_FORMULA.fields[0].parse(row.get("capacity_kg"))
        recovered = SF6_FORMULA.fields[1].parse(row.get("recovered_kg"))
        difference = capacity - recovered
        if difference < 0:
            warnings.append(f"第{index}条设备事件回收量大于铭牌容量，请核对。已保留其差值。")
        checked.append(dict(event_id=event_id, kind=kind, equipment=equipment,
                            capacity_kg=_decimal_text(capacity), recovered_kg=_decimal_text(recovered)))
        audit.append({"event_id": event_id, "kind": kind, "sf6_kg": _decimal_text(difference)})
        released[kind] += difference
    return checked, audit, released


def calculate_grid_enterprise(payload: Mapping) -> dict:
    payload = _record(payload, "电网核算输入")
    _expect_keys(payload, {"year","province","enterprise_name","scope_confirmed","electricity_factor","sf6_events",
                           "no_sf6_events",*(field.key for field in POWER_FIELDS)}, "电网核算输入")
    if payload.get("scope_confirmed") is not True:
        raise ValueError("请确认本年度省级输配电业务边界及完整的检修、退役明细。")
    year = str(payload.get("year", "")).strip()
    if not re.fullmatch(r"[1-9][0-9]{3}", year):
        raise ValueError("核算年度应为四位公历年份。")
    province = _text(payload.get("province"), "省级电网边界")
    enterprise = _text(payload.get("enterprise_name"), "企业名称", optional=True)
    warnings = []
    if int(year) <= 2016:
        warnings.append("本标准于 2016-06-01 实施，请核对所选年度的适用依据。")
    standard_rows, gwps = _standard_parameters()
    factor = _record(payload.get("electricity_factor"), "区域电力因子")
    _expect_keys(factor, ("value","source","version","location"),"区域电力因子")
    factor_value = LOSS_FORMULA.fields[-1].parse(factor.get("value"))
    factor_snapshot = {
        "key": "electricity_factor", "label": LOSS_FORMULA.fields[-1].label,
        "value": _decimal_text(factor_value), "unit": LOSS_FORMULA.fields[-1].unit,
        **{key: _text(factor.get(key), name, optional=True)
           for key, name in (("source", "因子来源"), ("version", "因子版本"), ("location", "因子位置"))},
    }
    activity = {field.key: field.parse(payload.get(field.key)) for field in POWER_FIELDS}
    try:
        with localcontext(Context(prec=POLICY.precision, rounding=POLICY.rounding)):
            events, event_trace, released = _checked_events(
                payload.get("sf6_events"), payload.get("no_sf6_events"), warnings
            )
            sf6 = released["REPAIR"] + released["RETIREMENT"]
            # Eq. (2) first sums equipment-level mass differences. Apply the
            # mass/GWP transformation once, after both groups have been added.
            sf6_amount = SF6_FORMULA.calculate({
                "capacity_kg": max(sf6, Decimal(0)), "recovered_kg": max(-sf6, Decimal(0)), "gwp": gwps["sf6_gwp"],
            })
            supply = activity["on_grid_mwh"] + activity["imports_mwh"] - activity["exports_mwh"]
            losses = supply - activity["sales_mwh"]
            network_amount = LOSS_FORMULA.calculate({**activity, "factor": factor_value}) * gwps["co2_gwp"]
            total = sf6_amount + network_amount
    except DecimalException as exc:
        raise ValueError("输入超出电网核算的数值范围，请核对设备及电量数据。") from exc
    if losses < 0:
        warnings.append("年度售电量大于供电量，计算保留负线损。请核对跨省电量及计量期间。")
    if not factor_snapshot["source"]:
        warnings.append("区域年平均供电因子的来源可补充，已按录入值计算。")
    lines = [
        {"key": "sf6", "source_key": "sf6", "line_key": line_key("sf6", "annual"), "gas_id": "SF6", "label": "六氟化硫设备检修与退役", "amount": _decimal_text(sf6_amount), "unit": "tCO₂e",
         "clause": "5.2.2 式（2）"},
        {"key": "grid_loss", "source_key": "grid_loss", "line_key": line_key("grid_loss", "annual"), "gas_id": "CO2", "label": "输配电损失", "amount": _decimal_text(network_amount), "unit": "tCO₂e",
         "clause": "5.2.3 式（3）～（5）"},
    ]
    return {
        "standard_id": STANDARD_ID, "standard_version": STANDARD_VERSION, "algorithm_version": ALGORITHM_VERSION,
        "numeric_profile": NUMBER_PROFILE, "year": int(year), "province": province, "enterprise_name": enterprise,
        "input_snapshot": {
            "year": int(year), "province": province, "enterprise_name": enterprise, "scope_confirmed": True,
            **{key: _decimal_text(number) for key, number in activity.items()},
            "sf6_events": events, "no_sf6_events": not events,
            "electricity_factor": {key: factor_snapshot[key] for key in ("value", "source", "version", "location")},
        },
        "parameter_snapshots": [factor_snapshot, *standard_rows], "lines": lines,
        "trace": {
            "events": event_trace, "repair_sf6_kg": _decimal_text(released["REPAIR"]),
            "retired_sf6_kg": _decimal_text(released["RETIREMENT"]), "released_sf6_kg": _decimal_text(sf6),
            "supply_mwh": _decimal_text(supply), "loss_mwh": _decimal_text(losses),
        },
        "total_unit": "tCO₂e", "total_tco2e": _decimal_text(total), "warnings": warnings,
    }


def example_payload() -> dict:
    """Synthetic acceptance input, not a reference emission factor or enterprise."""
    return prepare_enterprise(
        dict(enterprise_name="电网核算测试企业", year=2025, province="宁夏", scope_confirmed=True,
             on_grid_mwh="1000", imports_mwh="120", exports_mwh="70", sales_mwh="1010",
             electricity_factor="0.25", factor_source="仅供测试的合成因子"),
        {"retirements": [{"equipment": "测试设备甲", "capacity_kg": "100", "recovered_kg": "97"}],
         "repairs": [{"equipment": "测试设备乙", "capacity_kg": "50", "recovered_kg": "49"}]},
    )
