"""GB/T 32151.1—2015 发电企业年度核算和扁平输入适配。

按年计算燃料燃烧、碳酸盐脱硫及购入电力。购入电量不减售电量。报告期内企业
其他行业活动由其适用标准处理，混烧单元仅填可归属于化石燃料的活动量。
"""
from collections.abc import Mapping
from datetime import date
from .industry_output_identity import line_key
from decimal import Context, Decimal, DecimalException, localcontext

from packages.standards.industry_existing import POWER
from packages.standards.industry_formula import POLICY


STANDARD_ID = "gbt_32151_1_2015"
ALGORITHM_VERSION = "GBT32151.1-2015-POWER-1"
_RULES = {f.key: f for f in POWER}
_GROUPS = ("fuel", "desulfurization", "purchased_power")
_ROW_META = {"id", "label", "source_note"}
_ASH = ("slag_t", "slag_pct", "fly_ash_t", "fly_ash_pct", "collection_pct")
_COMMON = (("id", "明细编号（选填）", ""), ("label", "名称（选填）", ""))
_NOTE = (("source_note", "来源说明（选填）", ""),)


def _columns(key):
    return tuple((f.key, f.label, f.unit) for f in _RULES[key].fields)


FORM_SPEC = {
    "title": "发电企业年度二氧化碳排放核算",
    "headers": (("sold_power_mwh", "外售电量（选填，仅列示）", "MWh"),
                ("other_activity_note", "其他行业活动说明（选填）", "")),
    "tables": {
        "annual_solid": ("固液化石燃料（年度采用值）", _COMMON + _columns("fuel_solid") + _NOTE),
        "annual_gas": ("气体化石燃料（年度采用值）", _COMMON + _columns("fuel_gas") + _NOTE),
        "measured_coal": ("入炉煤（按月加权）", _COMMON + (
            ("oxidation_pct", "采用的年氧化率（与灰渣法择一）", "%"),
            *_columns("coal_oxidation")[3:],
        ) + _NOTE),
        "coal_months": ("入炉煤月度数据", (
            ("fuel_id", "对应入炉煤编号（仅有一条时可省）", ""), ("month", "月份", "月"),
            ("quantity", "月耗煤量（按日填时留空）", "t"), ("ncv", "活动水平用月平均热值（按日填时留空）", "GJ/t"),
            ("sample_ncv", "月混合样实测热值（与活动热值相同时可省）", "GJ/t"),
            ("element_pct", "收到基月元素碳含量", "%"),
        )),
        "coal_days": ("入炉煤日耗量及热值（可选）", (
            ("fuel_id", "对应入炉煤编号（仅有一条时可省）", ""), ("date", "日期（年-月-日）", ""),
            ("quantity", "日入炉煤量", "t"), ("ncv", "当日收到基低位发热量", "GJ/t"),
        )),
        "desulfurization": ("脱硫剂（逐期间、品种或批次）", _COMMON + _columns("desulfurization") + _NOTE),
        "purchased_power": ("购入电力（逐购电点或因子）", _COMMON + _columns("bought_power")
                            + (("region", "因子适用电网区域", ""),) + _NOTE),
    },
}


def _text(value, title, *, required=False):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError(f"{title}须为文本。")
    value = value.strip()
    if required and not value:
        raise ValueError(f"请填写{title}。")
    return value


def _check_fields(obj, allowed, title):
    if not isinstance(obj, Mapping):
        raise ValueError(f"{title}应为一组具名字段。")
    if set(obj) - set(allowed):
        raise ValueError(f"{title}含有其他方法的字段，请核对输入。")


def _rows(value, title):
    if not isinstance(value, list):
        raise ValueError(f"{title}应明确列出每一笔，未发生时填空列表。")
    return value


def _whole_number(raw, title, lower, upper):
    try:
        value = POLICY.parse(raw)
        if value != value.to_integral_value() or not lower <= value <= upper:
            raise ValueError
        return int(value)
    except (ArithmeticError, ValueError):
        raise ValueError(f"{title}须为 {lower}～{upper} 的整数。") from None


def _number(raw, title, *, minimum=0, maximum=None, positive=False):
    try:
        value = POLICY.parse(raw)
    except (ArithmeticError, ValueError):
        raise ValueError(f"请填写有效的{title}。") from None
    if value < minimum or (positive and value == 0) or (maximum is not None and value > maximum):
        raise ValueError(f"{title}超出允许范围。")
    return value


def _snapshot(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Mapping):
        return {key: _snapshot(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_snapshot(item) for item in value]
    return value


def _adopt(row, key, label, value, unit, method="录入", **details):
    return {
        "line_id": row["id"], "key": key, "label": label, "value": str(value), "unit": unit,
        "method": method, "source": _text(row.get("source_note"), "来源说明"), **details,
    }


def _direct(row, rule_id, parameters, extra_fields=()):
    rule = _RULES[rule_id]
    keys = {field.key for field in rule.fields}
    _check_fields(row, _ROW_META | keys | set(extra_fields), rule.title)
    values = {key: row[key] for key in keys if key in row}
    amount = rule.calculate(values)
    adopted = [
        _adopt(row, f.key, f.label, POLICY.parse(values[f.key]), f.unit)
        for f in rule.fields if f.key in parameters
    ]
    return amount, adopted, rule.clause


def _daily_activity(days, year, month, row, adopted):
    seen = set()
    total_mass = total_energy = Decimal(0)
    if not _rows(days, "日煤量明细"):
        raise ValueError("日煤量路径须有实际计量数据。")
    for day in days:
        _check_fields(day, {"date", "quantity", "ncv"}, "日煤量明细")
        try:
            stamp = date.fromisoformat(day.get("date", ""))
        except (ValueError, TypeError):
            raise ValueError("请使用有效的年-月-日日期。") from None
        if stamp.year != year or stamp.month != month or stamp in seen:
            raise ValueError("日煤量的日期与报告年月不一致或重复。")
        seen.add(stamp)
        mass = _number(day.get("quantity"), "日耗煤量")
        if mass or "ncv" in day:
            heat = _number(day.get("ncv"), "日低位发热量", positive=True)
            total_energy += mass * heat
            adopted.append(_adopt(row, f"d{stamp.isoformat()}_ncv", f"{stamp} 收到基低位发热量", heat, "GJ/t"))
        total_mass += mass
    return total_mass, total_energy


def _measured_coal(row, year):
    _check_fields(row, _ROW_META | {"method", "months", "oxidation_pct", *_ASH}, "月度煤数据")
    months = _rows(row.get("months"), "入炉煤月份")
    if not months:
        raise ValueError("请填写各用煤月份的耗煤量、热值和元素碳含量。")
    total_mass = total_energy = total_carbon = Decimal(0)
    seen_months = set()
    adopted = []
    for record in months:
        _check_fields(record, {"month", "quantity", "ncv", "sample_ncv", "element_pct", "days"}, "入炉煤月度数据")
        month = _whole_number(record.get("month"), "月份", 1, 12)
        if month in seen_months:
            raise ValueError(f"同一用煤明细重复填写了 {month} 月。")
        seen_months.add(month)
        if "days" in record:
            if "quantity" in record or "ncv" in record:
                raise ValueError("月活动水平采用日明细或月合计，请勿重复录入。")
            mass, energy = _daily_activity(record["days"], year, month, row, adopted)
            ncv = energy / mass if mass else None
        else:
            mass = _number(record.get("quantity"), "月耗煤量")
            ncv = _number(record.get("ncv"), "月低位发热量", positive=True) if mass or "ncv" in record else None
            energy = mass * ncv if ncv is not None else Decimal(0)
        if not mass:
            if "sample_ncv" in record:
                _number(record["sample_ncv"], "月混合样低位热值", positive=True)
            if "element_pct" in record:
                _number(record["element_pct"], "月元素碳含量", maximum=100)
            continue
        element = _number(record.get("element_pct"), "月元素碳含量", maximum=100)
        sample_ncv = _number(record.get("sample_ncv", ncv), "月混合样实测低位热值", positive=True)
        cc = _RULES["coal_month_carbon"].calculate({"element_pct": element, "ncv": sample_ncv})
        adopted.append(_adopt(row, f"m{month:02d}_sample_ncv", f"{month}月混合样低位发热量", sample_ncv, "GJ/t"))
        total_mass += mass
        total_energy += energy
        total_carbon += energy * cc
        adopted.extend((
            _adopt(row, f"m{month:02d}_ncv", f"{month}月低位发热量", ncv, "GJ/t"),
            _adopt(row, f"m{month:02d}_element", f"{month}月元素碳含量", element, "%"),
            _adopt(row, f"m{month:02d}_cc", f"{month}月单位热值含碳量", cc, "tC/GJ", "计算"),
        ))
    if not total_mass:
        raise ValueError("各月耗煤量均为零，无法推算年煤质；无煤活动时请留空该煤种。")
    year_ncv = _RULES["coal_annual_ncv"].calculate({"energy": total_energy, "mass": total_mass})
    year_cc = _RULES["coal_annual_cc"].calculate({"carbon": total_carbon, "energy": total_energy})
    fuel = {"quantity": total_mass, "ncv": year_ncv, "carbon_per_gj": year_cc}
    if "oxidation_pct" in row:
        if any(key in row for key in _ASH):
            raise ValueError("采用年氧化率和灰渣反算路径只能选一项。")
        oxidation = _number(row["oxidation_pct"], "采用的年氧化率", maximum=100)
        method = "录入"
    else:
        oxidation = _RULES["coal_oxidation"].calculate(fuel | {k: row[k] for k in _ASH if k in row})
        method = "计算"
    adopted.extend((
        _adopt(row, "ncv", "年平均低位发热量", year_ncv, "GJ/t", "计算"),
        _adopt(row, "carbon_per_gj", "年单位热值含碳量", year_cc, "tC/GJ", "计算"),
        _adopt(row, "oxidation_pct", "年碳氧化率", oxidation, "%", method),
    ))
    return _RULES["fuel_solid"].calculate(fuel | {"oxidation_pct": oxidation}), adopted, "5.2.2 式（2）～（6）"


def _item(group, row, year):
    if group == "fuel":
        method = row.get("method")
        if method == "measured_coal":
            return _measured_coal(row, year)
        if method not in ("annual_solid", "annual_gas"):
            raise ValueError("请明确固液燃料、气体燃料或入炉煤月度加权方法。")
        return _direct(row, "fuel_solid" if method == "annual_solid" else "fuel_gas",
                       {"ncv", "carbon_per_gj", "oxidation_pct"}, ("method",))
    if group == "desulfurization":
        return _direct(row, "desulfurization", {"purity_pct", "factor", "conversion_pct"})
    region = _text(row.get("region"), "采用因子适用的电网区域", required=True)
    amount, adopted, clause = _direct(row, "bought_power", {"factor"}, ("region",))
    for snapshot in adopted:
        snapshot["region"] = region
    return amount, adopted, clause


def _calculate(payload):
    _check_fields(payload, {"year", "enterprise_name", "scope_confirmed", *_GROUPS,
                            "sold_power_mwh", "other_activity_note"}, "发电企业年度输入")
    if payload.get("scope_confirmed") is not True:
        raise ValueError("请确认本年边界内燃料、脱硫和购入电力均已检查。")
    year = _whole_number(payload.get("year"), "核算年度", 1, 9999)
    _text(payload.get("enterprise_name"), "企业名称")
    lines, parameters, warnings = [], [], []
    if year < 2016:
        warnings.append("报告年度早于本版标准实施年份，请核对采用依据。")
    if year == 2016:
        warnings.append("本标准于 2016 年 6 月 1 日实施，本年度包含实施前期间。")
    if "sold_power_mwh" in payload:
        sold = _number(payload["sold_power_mwh"], "外售电量")
        if sold:
            warnings.append("外售电量已单列，式（10）以购入量计算。")
    if _text(payload.get("other_activity_note"), "其他行业活动说明"):
        warnings.append("兼营活动中的其他行业排放需另行核算。")
    seen_ids = set()
    totals = dict.fromkeys(_GROUPS, Decimal(0))
    group_labels = {"fuel": "燃料", "desulfurization": "脱硫剂", "purchased_power": "购入电力"}
    for group in _GROUPS:
        for index, row in enumerate(_rows(payload.get(group), group_labels[group]), 1):
            location = f"{group_labels[group]}第 {index} 行"
            try:
                if not isinstance(row, Mapping):
                    raise ValueError("请填写明细。")
                identifier = _text(row.get("id"), "明细编号", required=True)
                if identifier in seen_ids or identifier != row["id"]:
                    raise ValueError("明细编号重复或包含首尾空格。")
                seen_ids.add(identifier)
                title = _text(row.get("label"), "名称") or location
                _text(row.get("source_note"), "来源说明")
                amount, adopted, clause = _item(group, row, year)
            except ValueError as exc:
                raise ValueError(f"{location}：{exc}") from exc
            lines.append({"id": identifier, "group": group, "label": title, "amount": str(amount),
                          "unit": "tCO₂", "clause": clause, "gas_id": "CO2", "source_key": group,
                          "line_key": line_key(group, identifier)})
            totals[group] += amount
            parameters.extend(adopted)
    if not lines:
        warnings.append("已确认本年三类排放源均无活动。")
    elif any(not p["source"] for p in parameters):
        warnings.append("部分参数未填来源说明，本次采用录入或据此计算的数值。")
    return {
        "standard_id": STANDARD_ID, "standard_version": "2015", "algorithm_version": ALGORITHM_VERSION,
        "year": year, "input_snapshot": _snapshot(payload), "parameter_snapshots": parameters,
        "lines": lines, "subtotals": {group: str(value) for group, value in totals.items()},
        "total_tco2e": str(sum(totals.values(), Decimal(0))), "total_unit": "tCO₂", "warnings": warnings,
    }


def calculate_power_enterprise(payload):
    """Calculate one annual boundary. All source arrays and the scope declaration are explicit."""
    with localcontext(Context(prec=POLICY.precision, rounding=POLICY.rounding)):
        try:
            return _calculate(payload)
        except DecimalException as exc:
            raise ValueError("数值超出可计算范围，请核对数量级和单位。") from exc


def prepare_enterprise(header, tables):
    """Build canonical input from repeated GUI/Excel tables without doing business arithmetic."""
    _check_fields(tables, FORM_SPEC["tables"], "发电企业输入表")
    _check_fields(header, {"year", "enterprise_name", "scope_confirmed", "sold_power_mwh", "other_activity_note"}, "表头")
    payload = {k: v for k, v in header.items() if v not in ("", None)}
    confirmation = payload.get("scope_confirmed")
    if isinstance(confirmation, str):
        payload["scope_confirmed"] = confirmation.strip().lower() in ("是", "已确认", "true", "1")
    payload.update(fuel=[], desulfurization=[], purchased_power=[])
    coal = {}
    for tab, (_, columns) in FORM_SPEC["tables"].items():
        if tab in ("coal_months", "coal_days"):
            continue
        for index, raw in enumerate(_rows(tables.get(tab, []), tab), 1):
            _check_fields(raw, {key for key, _, _ in columns}, FORM_SPEC["tables"][tab][0])
            row = {key: val for key, val in raw.items() if val not in ("", None)}
            if not row:
                continue
            row.setdefault("id", f"{tab}-{index}")
            if tab in ("annual_solid", "annual_gas", "measured_coal"):
                row["method"] = tab
                payload["fuel"].append(row)
                if tab == "measured_coal":
                    identifier = _text(row["id"], "入炉煤编号", required=True)
                    if identifier in coal:
                        raise ValueError("入炉煤编号重复。")
                    coal[identifier] = row["months"] = []
            else:
                payload[tab].append(row)
    for raw in _rows(tables.get("coal_months", []), "入炉煤月度数据"):
        _check_fields(raw, {key for key, _, _ in FORM_SPEC["tables"]["coal_months"][1]}, "入炉煤月度数据")
        row = {key: val for key, val in raw.items() if val not in ("", None)}
        if not row:
            continue
        fuel_id = row.pop("fuel_id", None)
        if fuel_id is None and len(coal) == 1:
            fuel_id = next(iter(coal))
        if not isinstance(fuel_id, str) or fuel_id not in coal:
            raise ValueError("月度数据应关联本表中一个已填写的入炉煤编号。")
        coal[fuel_id].append(row)
    for raw in _rows(tables.get("coal_days", []), "入炉煤日计量"):
        _check_fields(raw, {key for key, _, _ in FORM_SPEC["tables"]["coal_days"][1]}, "入炉煤日计量")
        day = {key: val for key, val in raw.items() if val not in ("", None)}
        if not day:
            continue
        fuel_id = day.pop("fuel_id", None)
        if fuel_id is None and len(coal) == 1:
            fuel_id = next(iter(coal))
        try:
            stamp = date.fromisoformat(day["date"])
        except (ValueError, KeyError, TypeError):
            raise ValueError("日计量需填写有效的年-月-日日期。") from None
        if not isinstance(fuel_id, str) or fuel_id not in coal:
            raise ValueError("日计量应关联已填的入炉煤编号。")
        match = [m for m in coal[fuel_id] if _whole_number(m.get("month"), "月份", 1, 12) == stamp.month]
        if len(match) != 1:
            raise ValueError("日计量应关联同一入炉煤明细中唯一的月份。")
        match[0].setdefault("days", []).append(day)
    return payload

