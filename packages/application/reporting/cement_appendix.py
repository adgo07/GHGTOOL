"""Project available enterprise-level GB/T 32151.8—2023 Appendix B evidence."""

from .types import ReportCell, ReportRow, ReportSection, ReportTable


def _rows(values):
    return tuple(ReportRow(tuple(ReportCell(str(value)) for value in row)) for row in values)


def cement_appendix(record, raw, trace):
    adopted = raw.get("adopted_input", {})
    if adopted.get("scope_confirmed") is not True or "tables" not in adopted:
        return ()
    tables = adopted["tables"]
    lines = trace["lines"]
    frozen_by_row = {(line.get("source_key"), line.get("source_id")): line for line in lines}
    headings = {
        "fuel_solid": "化石燃料燃烧碳排放", "fuel_gas": "化石燃料燃烧碳排放",
        "clinker": "过程碳排放量", "clinker_inventory": "过程碳排放量",
        "bought_power": "购入电力产生的碳排放", "sold_power": "输出电力产生的碳排放",
        "bought_heat": "购入热力产生的碳排放", "sold_heat": "输出热力产生的碳排放",
    }
    result_rows = [
        (headings[line["source_key"]], line["label"], line["amount"])
        for line in lines if line.get("source_key") in headings
    ]
    if len(result_rows) != len(lines):
        return ()
    result_rows.extend((
        ("企业层级碳排放总量", "不包括购入和输出的电力和热力", "原记录未单独保存"),
        ("企业层级碳排放总量", "包括购入和输出的电力和热力", record.calculation_result.total_amount),
    ))
    output = [ReportTable("cement-b1", "表 B.1　报告主体企业层级年度碳排放量报告",
                          ("排放源类别", "核算明细", "排放量（tCO₂）"), _rows(result_rows))]
    missing_fields = "原记录未单独保存"
    for suffix, number, name, unit in (("power", "B.4", "电力", "MWh"), ("heat", "B.5", "热力", "GJ")):
        values = []
        for prefix, direction in (("bought", "购入"), ("sold", "输出")):
            key = f"{prefix}_{suffix}"
            for row in tables.get(key, ()):
                line = frozen_by_row.get((key, row.get("id")))
                if line is None:
                    continue
                activity = row.get("quantity")
                factor = row.get("factor")
                values.append((
                    f"{direction} · {line['label']}",
                    activity if activity not in (None, "") else missing_fields,
                    factor if factor not in (None, "") else missing_fields, line["amount"],
                ))
        if not values:
            continue
        output.append(ReportTable(
            f"cement-{number.lower()}", f"表 {number}　企业层级购入和输出{name}对应的活动数据及排放因子数据一览表",
            ("项目", f"{name}量（{unit}）", f"排放因子（tCO₂/{unit}）", "计入企业总量的排放贡献（tCO₂）"),
            _rows(values),
        ))
    return (ReportSection("cement-annex-b", "附录 B 企业层级核算数据", tuple(output), (
        "各排放明细按冻结结果列示。输出电力和热力直接列示冻结记录中带符号的排放贡献。",
    )),)
