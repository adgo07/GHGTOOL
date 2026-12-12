"""Power-enterprise fuel parameters referenced by GB/T 32151.1—2015."""
import json
from importlib.resources import files

from .industry_formula import POLICY
from .industry_input_values import _decimal_input

REFERENCE = json.loads(files(__package__).joinpath("power_2015_fuel_parameters.json").read_text(encoding="utf-8"))
FUELS = REFERENCE["fuels"]
UNLISTED = "表 B.1 未列（名称栏填实际品种）"
FIELDS = {"carbon_per_gj": "单位热值含碳量", "oxidation_pct": "碳氧化率"}
SOURCE = REFERENCE["standard"] + " " + REFERENCE["source"]


def required_factors(method, row):
    kind = row.get("fuel_kind")
    if kind == UNLISTED:
        name = row.get("label")
        if not isinstance(name, str) or not name.strip() or name.strip() in {*FUELS, "燃煤", "其他", UNLISTED}:
            raise ValueError("表 B.1 未列燃料须在名称栏填写实际品种；已列燃料请按具体品种填报。")
        return {}
    if method == "annual_solid" and kind == "燃煤":
        return {}
    if not isinstance(kind, str) or kind not in FUELS or FUELS[kind]["method"] != method:
        choices = "、".join(name for name, values in FUELS.items() if values["method"] == method)
        raise ValueError(f"请按实际燃料品种和计量单位填报。表 B.1 本栏的油气品种为{choices}。")
    reference = FUELS[kind]
    for field, label in FIELDS.items():
        entered = row.get(field)
        if entered not in (None, "") and _decimal_input(entered, f"{kind}的{label}") != POLICY.parse(reference[field]):
            unit = "tC/GJ" if field == "carbon_per_gj" else "%"
            raise ValueError(f"{kind}的{label}按表 B.1 取 {reference[field]} {unit}，请核对填报值。")
    return {field: reference[field] for field in FIELDS}

def unlisted_source(field, basis):
    """Require a named, locatable source for this individual adopted parameter."""
    text = basis.strip() if isinstance(basis, str) else ""
    mode, separator, evidence = text.replace(":", "：", 1).partition("：")
    document, location_separator, location = evidence.replace("|", "｜").partition("｜")
    if (not separator or mode not in {"资料", "实测", "检测报告", "计算"} or not location_separator
            or not document.strip() or not location.strip()):
        raise ValueError(f"未列燃料的{FIELDS[field]}须单独填写可查依据，例如“资料：检测报告名称｜报告编号及页码”。")
    return {"source": text, "location": location.strip(), "selection_method":
            "ENTERPRISE_MEASURED" if mode in {"实测", "检测报告"} else "MANUAL_OVERRIDE"}
