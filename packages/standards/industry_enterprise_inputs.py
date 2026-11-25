"""Cartesian input choices and adopted steam properties for annual industry calculations."""
from collections.abc import Mapping
from decimal import Decimal
import unicodedata
import re
from packages.standards.carbon_material import SteamKind
from packages.standards.carbon_material_steam_if97 import evaluate_if97_steam
from packages.standards.industry_formula import Field, POLICY


def year_number(value):
    if isinstance(value, bool) or not isinstance(value, (str, int)) or not re.fullmatch(r"[1-9][0-9]{3}", str(value)):
        raise ValueError("请填写四位自然年。")
    return int(value)


def evaluate_activity(op, values, known_heat=None):
    if op.key not in {"steam_saturated", "steam_superheated"}:
        return op.calculate(values), None
    if values.keys() != {field.key for field in op.fields}:
        raise ValueError("请核对蒸汽质量、绝压、排放因子及所选状态要求的温度。")
    parsed = {field.key: field.parse(values[field.key]) for field in op.fields}
    kind = SteamKind.SATURATED if op.key == "steam_saturated" else SteamKind.SUPERHEATED
    steam = evaluate_if97_steam(steam_kind=kind, pressure_mpa=parsed["pressure"],
                                temperature_c=parsed.get("temperature"), policy=POLICY,
                                numeric_profile_id="GHGTOOL_CARBON_DECIMAL40_CURRENT")
    if known_heat is None:
        raise ValueError("该标准未登记与蒸汽物性对应的热量换算。")
    amount = known_heat.calculate({"quantity": parsed["quantity"], "enthalpy": steam.enthalpy_kj_per_kg,
                              "factor": parsed["factor"]})
    adopted = {"key": "if97_enthalpy", "label": "采用的蒸汽比焓", "value": steam.output_enthalpy_lexeme,
               "unit": "kJ/kg", "version": steam.implementation_version, "revision": steam.implementation_revision,
               "implementation": steam.implementation, "property_method": steam.method_version,
               "phase": steam.actual_phase, "numeric_profile": steam.numeric_profile_id}
    return amount, adopted


def choice_list(value, allowed, label, allow_none=False):
    if isinstance(value, str):
        if allow_none and value.strip() == "无":
            return []
        choices = re.split(r"[,，、;；\n]+", value)
    elif isinstance(value, (tuple, list)):
        choices = value
    else:
        raise ValueError(f"请填写{label}。")
    lookup = {text: key for key, text in allowed.items()}
    result = []
    for choice in choices:
        if not isinstance(choice, str):
            raise ValueError(f"{label}中存在无法识别的选项。")
        key = lookup.get(choice.strip(), choice.strip())
        if key not in allowed or key in result:
            raise ValueError(f"请核对{label}中的“{choice}”，按列出的名称填写，每项一次。")
        result.append(key)
    if not result and not allow_none:
        raise ValueError(f"请填写{label}。")
    return result


def yes_no(value, label):
    if value is True or value == "是":
        return True
    if value is False or value == "否":
        return False
    raise ValueError(f"请用“是”或“否”明确{label}。")


def blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


DISCLOSURES = {"green_power": ("外购绿色电力", "MWh"), "ccus": ("CCUS 减排量及方法说明", "tCO₂e"),
               "outsourcing": ("外协工序说明", "文字")}


def validate_disclosures(raw, allowed_kinds, purchased_mwh):
    if not isinstance(raw, (list, tuple)):
        raise ValueError('请按重复行填写单列资料。')
    result = []
    green = Decimal(0)
    seen = set()
    for row in raw:
        if not isinstance(row, Mapping) or set(row) != {"kind", "label", "value"}:
            raise ValueError("单列资料须包含类别、明细名称及用量或说明。")
        kind, label = row["kind"], row["label"]
        if not isinstance(kind, str) or kind not in allowed_kinds or not isinstance(label, str) or not label.strip():
            raise ValueError("单列资料的类别或名称不完整。")
        identity = kind, unicodedata.normalize("NFKC", label.strip()).casefold()
        if identity in seen:
            raise ValueError("同一笔单列资料已登记。")
        seen.add(identity)
        title, unit = DISCLOSURES[kind]
        if kind == "outsourcing":
            value = row["value"]
            if not isinstance(value, str) or not value.strip():
                raise ValueError("请填写外协工序说明。")
        else:
            value = str(Field("value", title, unit).parse(row["value"]))
            if kind == "green_power":
                green += Decimal(value)
        result.append(dict(kind=kind, label=label.strip(), value=value, unit=unit))
    if green > purchased_mwh:
        raise ValueError("单列外购绿电量超过同一边界和年度的购入电量。")
    return result
