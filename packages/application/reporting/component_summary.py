"""Standard summary rows that have an explicit counterpart in frozen enterprise line items."""
from decimal import Decimal, localcontext

from packages.standards.industry_formula import POLICY
from .annual_format import report_formats
from .tables import report_table
from .types import ReportSection


def component_summary(record, raw, trace):
    profile = report_formats()[record.standard_id]
    config = profile.get("summary_components")
    if not config or not raw.get("header", {}).get("scope_confirmed"):
        return ()
    groups = {}
    names = {}
    for label, keys, indirect in config:
        groups[label] = [Decimal(0), indirect]
        for key in keys.split():
            names[key] = label
    with localcontext(POLICY.context()):
        for line in trace["lines"]:
            name = names.get(line.get("source_key")) or names.get(line.get("component"))
            if name is None:
                return ()
            groups[name][0] += Decimal(line["amount"])
        total = sum(v for v, _ in groups.values())
        if total != record.calculation_result.total_amount:
            return ()
        direct = sum(v for v, indirect in groups.values() if not indirect)
    rows = [(label, str(value)) for label, (value, _) in groups.items()]
    if profile.get("summary_direct"):
        rows.append(("不含购入、输出电力和热力的排放合计", str(direct)))
    rows.append(("企业排放总量", str(record.calculation_result.total_amount)))
    number = profile["tables"][0]
    summary = report_table("component-summary", f"表 {number}　报告主体年度排放量汇总表",
                     ("排放源类别", f"排放量（{record.calculation_result.total_unit}）"), rows,
                     ("各分项按其对企业总量的贡献列示，扣减项带负号。",))
    return (ReportSection("component-summary", "企业年度排放汇总附表", (summary,)),)
