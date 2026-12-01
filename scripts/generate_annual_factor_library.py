"""Generate the offline parameter-library index from the approved edition-by-edition audit."""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from packages.application.enterprise_registry import INDUSTRIES, industry_module
from packages.standards.national_default_factors import _bindings


AUDIT = ROOT / "docs/governance/NCSC_FINAL_MATCHING_CATALOG.md"
ASSET = ROOT / "packages/standards/annual_factor_library.json"
EXPECTED = Counter({
    "国家库可用": 128,
    "国库有相关项，口径不同": 268,
    "国库缺同口径值": 223,
    "需原始方法说明": 11,
    "按原文取得专门证据": 5,
})


def generate():
    audit = AUDIT.read_text(encoding="utf-8").split("## 逐年度输入位置", 1)[1].split("## 回归验收索引", 1)[0]
    sections = re.split(r"^### 第\d+部分\s*$", audit, flags=re.MULTILINE)[1:]
    counts = Counter()
    standards = {}
    scopes = _bindings()
    for section in sections:
        part, version = re.search(r"GB/T 32151\.(\d+)—(\d+)", section).groups()
        standard = f"gbt_32151_{part}_{version}"
        spec = industry_module(standard).FORM_SPEC
        tables = {"header": ("企业信息", spec["headers"]), **spec["tables"]}
        records = {}
        for line in section.splitlines():
            if not line.startswith("|") or line.startswith(("| 输入分项", "| ---")):
                continue
            activity, parameter, unit, status, notes = (cell.strip() for cell in line.strip("|").split("|"))
            direction_match = re.search(r"（(购入|输出)）$", activity)
            direction = direction_match[1] if direction_match else ""
            title = activity[:direction_match.start()] if direction_match else activity
            matches = [(table, field) for table, (label, fields) in tables.items() if label == title
                       for field, field_label, field_unit in fields if (field_label, field_unit) == (parameter, unit)]
            if len(matches) != 1:
                raise ValueError(f"无法唯一绑定已审计位置 {standard} / {activity} / {parameter}: {matches}")
            table, field = matches[0]
            key = f"{table}.{field}" + (f"@{direction}" if direction else "")
            if key in records:
                raise ValueError(f"重复审计位置 {standard} / {key}")
            flow = {"购入": "purchase", "输出": "export"}.get(direction)
            if status == "国家库可用" and not any(
                scope[:2] == (standard, f"{table}.{field}") and (flow is None or scope[-1] == flow)
                for scope in scopes
            ):
                raise ValueError(f"未找到已登记绑定 {standard} / {key}")
            notes = re.sub(r"\s*\[([^]]+)\]\(([^)]+)\)", "", notes)
            records[key] = [activity, parameter, unit, status, notes]
            counts[status] += 1
        standards[standard] = records
    if counts != EXPECTED or standards.keys() != INDUSTRIES.keys():
        raise ValueError(f"与已批准逐版审计不一致: {counts} / {standards.keys() ^ INDUSTRIES.keys()}")
    document = {"schema_version": 1, "asset_version": "annual-factor-applicability-v1", "standards": standards}
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    output = generate()
    if sys.argv[1:] == ["--check"]:
        if ASSET.read_text(encoding="utf-8") != output:
            raise SystemExit("逐版审计索引与生成结果不一致。")
    else:
        ASSET.write_text(output, encoding="utf-8")
