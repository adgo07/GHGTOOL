"""Generate independently checked industry Excel input examples using the production template."""
from __future__ import annotations

import argparse
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import load_workbook

from packages.application.enterprise_accounting import COMMON_FIELDS, EnterpriseCalculator, EnterpriseInput, INDUSTRIES, industry_module
from packages.application.enterprise_workbook import read_enterprise_template, template_tables, write_enterprise_template


ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "conformance" / "regional"
DEFAULT_DESTINATION = ROOT / "dist" / "all-standards-examples"


def fill_and_verify(path, sid, case):
    spec = industry_module(sid).FORM_SPEC
    write_enterprise_template(path, sid, spec)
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
    header, tables = read_enterprise_template(path, sid, spec)
    value = EnterpriseInput.make(sid, "example.annual", header, tables)
    outcome = EnterpriseCalculator(sid).calculate(value)
    if not outcome.successful or Decimal(outcome.result.total_amount) != Decimal(case["expected"]):
        raise ValueError(f"{path.name} 回读核算与独立预期 {case['expected']} 不符。")
    return outcome.result.total_unit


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
    with TemporaryDirectory(dir=destination.parent, prefix="qz-examples-") as temporary:
        staging = Path(temporary) / "workbooks"
        staging.mkdir()
        summary = ["# 行业年度核算示例工作簿", "",
                   f"{len(cases)} 份工作簿均使用软件的行业输入模板。活动量和项目采用的排放因子为合成数据，仅供核对软件。标准指定或缺省的 GWP 按相应行业的表征规则处理。",
                   "", "在对应行业选择导入 Excel 后预览，可将未修约结果与下表的独立预期逐项对照。表中年度是各测试场景设定的输入年份。",
                   "", "| 标准 | 示例工作簿 | 年度 | 独立预期排放量 |", "|---|---|---:|---:|"]
        for sid in sorted(cases, key=lambda name: int(name.split("_")[2])):
            case = cases[sid]
            _, _, part, version = sid.split("_")
            title = INDUSTRIES[sid][0]
            name = f"{int(part):02d} {title}.xlsx"
            unit = fill_and_verify(staging / name, sid, case)
            summary.append(f"| GB/T 32151.{part}—{version} | [{title}](<{name}>) | {case['header']['year']} | {case['expected']} {unit} |")
        (staging / "示例清单.md").write_text("\n".join(summary) + "\n", encoding="utf-8")
        staging.rename(destination)
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="生成并回读核对各行业年度示例工作簿")
    parser.add_argument("--output", type=Path, default=DEFAULT_DESTINATION)
    print(build_examples(parser.parse_args().output))
