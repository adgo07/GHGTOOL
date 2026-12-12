"""Annual cold-store refrigerant characterization under GB/T 32151.50—2025."""
from decimal import Decimal, localcontext
from importlib.resources import files
import json
import re

from .industry_formula import POLICY
from .industry_input_values import _decimal_input

REFERENCE = json.loads(files(__package__).joinpath("cold_store_refrigerants.json").read_text(encoding="utf-8"))
SPECIES = REFERENCE["species"]
KNOWN = SPECIES | REFERENCE["blends"]
OTHER = "其他混合物"
FIELDS = (
    ("refrigerant_code", "冷媒编号（其他混合物在明细名称栏填实际品种）", ""),
    ("composition", "其他混合物的组分质量分数（如 R32=40%, R125=60%）", ""),
    ("composition_source", "配比底表的资料名称及编号或页码", ""),
)


def characterize(row):
    code = row.get("refrigerant_code") or row.get("label")
    code = code.strip() if isinstance(code, str) else ""
    basis = REFERENCE["standard"] + " " + REFERENCE["location"]
    if code in KNOWN:
        if row.get("composition") or row.get("composition_source"):
            raise ValueError("已列冷媒按附录 D 取值。如采用其他配方，请选择其他混合物并标明实际名称。")
        value = Decimal(KNOWN[code])
        source = f"{basis} · {code}"
    elif code == OTHER:
        name = str(row.get("label") or "").strip()
        receipt = str(row.get("composition_source") or "").strip()
        if not name or name in {*KNOWN, OTHER} or not receipt:
            raise ValueError("请填写混合物的实际名称以及配比底表的资料名称及定位。")
        weights = {}
        for term in re.split(r"[,，;；\n]", str(row.get("composition") or "")):
            match = re.fullmatch(r"\s*(R[\w-]+)\s*[=＝]\s*(\d+(?:\.\d+)?)\s*[%％]\s*", term)
            if not match or match[1] not in SPECIES or match[1] in weights:
                raise ValueError("请逐项填写互不重复的附录 D 单质编号和质量百分比，如 R32=40%, R125=60%。")
            weights[match[1]] = POLICY.parse(match[2])
        with localcontext(POLICY.context()):
            if len(weights) < 2 or min(weights.values()) <= 0 or sum(weights.values()) != 100:
                raise ValueError("混合物须有至少两种不同组分，质量分数均须大于零且合计等于 100%。")
            value = sum(Decimal(SPECIES[k]) * fraction / 100 for k, fraction in weights.items())
        formula = " + ".join(f"{fraction}% × {SPECIES[k]}（{k}）" for k, fraction in weights.items())
        source = f"{receipt}；{basis}；{formula} = {value}"
    else:
        raise ValueError("请选择附录 D 的冷媒编号，或选择其他混合物并填报组分底表。")
    if row.get("gwp") not in ("", None) and _decimal_input(row["gwp"], "冷媒的全球变暖潜势（GWP）") != value:
        raise ValueError(f"该冷媒的 GWP 应为 {value}，请核对附录 D 或组分底表。")
    return value, source
