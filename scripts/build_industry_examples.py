"""Generate independently checked industry Excel input examples using the production template."""
from __future__ import annotations

import argparse
from decimal import Decimal
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from packages.application.enterprise_accounting import COMMON_FIELDS, EnterpriseCalculator, EnterpriseInput, industry_module
from packages.application.enterprise_registry import INDUSTRIES
from packages.excel.enterprise_workbook import read_enterprise_template, template_tables, write_enterprise_template
from packages.standards.industry_factor_policy import annual_factor_form
from scripts.standalone_industry_probe import _fixture_input, _positive_fixture


CASES = ROOT / "conformance" / "regional"
DEFAULT_DESTINATION = ROOT / "dist" / "all-standards-examples"


def fill_and_verify(path, sid, case, missing_source=None):
    formula_spec = industry_module(sid).FORM_SPEC
    spec = annual_factor_form(sid, formula_spec)
    write_enterprise_template(path, sid, formula_spec)
    book = load_workbook(path)
    try:
        fields = (*COMMON_FIELDS, *spec["headers"])
        if case["header"].keys() - {f[0] for f in fields} or case["tables"].keys() - spec["tables"].keys():
            raise ValueError(f"{sid} 样例含模板未接收的字段。")
        for index, (key, _, _) in enumerate(fields, 2):
            value = case["header"].get(key)
            if isinstance(value, bool):
                value = "是" if value else "否"
            if value is not None:
                book["企业信息"].cell(index, 2, value)
        for key, title, _, columns in template_tables(spec):
            keys = [f[0] for f in columns]
            for entry in case["tables"].get(key, []):
                if entry.keys() - set(keys):
                    raise ValueError(f"{sid} {title} 含无法写入的列。")
                book[title].append([entry.get(k) for k in keys])
        book.save(path)
    finally:
        book.close()
    header, tables = read_enterprise_template(path, sid, formula_spec)
    value = EnterpriseInput.make(sid, "example.annual", header, tables)
    outcome = EnterpriseCalculator(sid).calculate(value)
    if missing_source:
        if not outcome.blocked or not any(
            missing_source in problem.message and "取值依据" in problem.message for problem in outcome.problems
        ):
            raise ValueError(f"{path.name} 未按预期提示待补的因子 {missing_source}。")
        return None
    if not outcome.successful or Decimal(outcome.result.total_amount) != Decimal(case["expected"]):
        raise ValueError(f"{path.name} 回读核算与独立预期 {case['expected']} 不符。")
    return outcome.result.total_unit


def _example_case(sid, original, review):
    case = _fixture_input(sid, original, review)
    case["header"]["enterprise_name"] = f"合成演示 · {INDUSTRIES[sid][0]}"
    if "positive" in review:
        case = _positive_fixture(case, review["positive"])
        case["expected"] = review["positive"]["expected"]
        return case, None, review["positive"]["calculation_note"]
    case["expected"] = review.get("corrected_total", case["expected"])
    if "missing_source" in review:
        if sid != "gbt_32151_2_2015":
            raise ValueError(f"{sid} 须明确声明待补的输入字段。")
        case["header"]["electricity_factor"] = ""
        case["header"]["factor_source"] = ""
        return case, review["missing_source"], "补录报告年度适用的区域供电因子及发布依据后再预览。"
    return case, None, "项目活动量与来源依据为合成演示。"


def build_examples(destination: Path) -> Path:
    destination = destination.resolve()
    if destination.exists():
        raise FileExistsError(f"已有目录或同名文件，请指定新的示例目录：{destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    cases = {}
    for path in sorted(CASES.glob("*_enterprise_forms.json")):
        group = json.loads(path.read_text(encoding="utf-8-sig"))
        if group.keys() & cases.keys():
            raise ValueError("年度样例中有重复标准。")
        cases.update(group)
    if set(cases) != set(INDUSTRIES):
        raise ValueError("年度样例未覆盖全部行业。")
    reviews = json.loads((CASES / "standalone_factor_acceptance.json").read_text(encoding="utf-8"))
    if set(reviews) != set(cases):
        raise ValueError("样例工作簿与来源复核清单的版次不一致。")
    with TemporaryDirectory(dir=destination.parent, prefix="qz-examples-") as temporary:
        staging = Path(temporary) / "workbooks"
        staging.mkdir()
        summary = ["# 行业年度核算示例工作簿", "",
                   f"{len(cases)} 份工作簿均使用软件的行业输入模板。活动量、项目检测数据和外部核算依据均为合成演示。标准规定的固定系数和 GWP 按适用规则处理。",
                   "", "请在对应行业导入 Excel 后预览，有预期排放量的示例可逐项对照。“待补适用因子”工作簿在补充相符数据前可保存为草稿，预览将提示缺项。",
                   "", "| 标准 | 示例工作簿 | 年度 | 预览预期 | 说明 |", "|---|---|---:|---|---|"]
        for sid in sorted(cases, key=lambda name: int(name.split("_")[2])):
            case, missing_source, note = _example_case(sid, cases[sid], reviews[sid])
            _, _, part, version = sid.split("_")
            title = INDUSTRIES[sid][0]
            name = f"{int(part):02d} {title}.xlsx"
            unit = fill_and_verify(staging / name, sid, case, missing_source)
            preview = f"{case['expected']} {unit}" if unit else f"待补适用因子 · {missing_source}"
            summary.append(f"| GB/T 32151.{part}—{version} | [{title}](<{name}>) | {case['header']['year']} | {preview} | {note} |")
        (staging / "示例清单.md").write_text("\n".join(summary) + "\n", encoding="utf-8")
        staging.rename(destination)
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="生成并回读核对各行业年度示例工作簿")
    parser.add_argument("--output", type=Path, default=DEFAULT_DESTINATION)
    print(build_examples(parser.parse_args().output))
