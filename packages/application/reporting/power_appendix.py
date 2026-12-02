"""GB/T 32151.1—2015 report appendix, using the archived annual parameters."""

from .types import ReportCell, ReportRow, ReportSection, ReportTable


def _table(key, title, columns, rows):
    return ReportTable(key, title, columns, tuple(
        ReportRow(tuple(ReportCell(str(value)) for value in row)) for row in rows
    ))


def power_appendix(record, raw, trace, provenance):
    data = raw.get("adopted_input", {})
    groups = (("fuel", "化石燃料燃烧"), ("desulfurization", "脱硫过程"), ("purchased_power", "购入电力"))
    if not data.get("scope_confirmed") or not all(
        key in data and key in trace.get("subtotals", {}) for key, _ in groups
    ):
        return ()
    totals = [("企业二氧化碳排放总量", str(record.calculation_result.total_amount))]
    totals.extend((label, trace["subtotals"][key]) for key, label in groups)
    unlisted = []
    amounts = {(line["group"], line["id"]): line for line in trace["lines"]}
    frozen_parameters = provenance.get("parameters", ())
    if not frozen_parameters:
        return ()
    parameters = {(p["line_id"], p["key"]): p["value"] for p in frozen_parameters if p.get("line_id")}
    activities, factors, calculations = [], [], []
    for group, category in groups:
        for row in data.get(group, ()):
            identity = row["id"]
            line = amounts.get((group, identity))
            if line is None:
                return ()
            label = line["label"]
            if group == "fuel":
                unit = "万Nm³" if row["method"] == "annual_gas" else "t"
                quantity = row.get("quantity", "年度总量原记录未单独保存")
                heat, carbon, oxygen = (parameters.get((identity, k), "原记录未注明") for k in ("ncv", "carbon_per_gj", "oxidation_pct"))
                activities.append((category, label, quantity, unit, heat, "GJ/" + unit))
                factors.extend(((category, label, "单位热值含碳量", carbon, "tC/GJ"),
                                (category, label, "碳氧化率", oxygen, "%")))
                for parameter in frozen_parameters:
                    if parameter.get("line_id") == identity and parameter.get("method") == "未列燃料凭证":
                        unlisted.append((label, parameter["label"], parameter["value"], parameter["unit"], parameter["source"]))
                if row["method"] == "measured_coal":
                    expression = "以冻结的逐月耗煤量及年煤质参数为依据"
                else:
                    expression = f"{quantity} × {heat} × {carbon} × {oxygen}/100 × 44/12"
            elif group == "desulfurization":
                quantity, base, purity, conversion = (row[k] for k in ("quantity", "factor", "purity_pct", "conversion_pct"))
                factors.append((category, label, "碳酸盐基础排放因子", base, "tCO₂/t"))
                factors.append((category, label, "该组分转化率", conversion, "%"))
                activities.append((category, label + " · 脱硫剂", quantity, "t", "—", "—"))
                activities.append((category, label + " · 碳酸盐纯度", purity, "%", "—", "—"))
                expression = f"{quantity} × {purity}/100 × {base} × {conversion}/100"
            else:
                activities.append((category, label, row["quantity"], "MWh", "—", "—"))
                factors.append((category, label, "区域电网供电因子", row["factor"], "tCO₂/MWh"))
                expression = f"{row['quantity']} × {row['factor']}"
            calculations.append(f"{label}（{line['clause']}）：{expression} = {line['amount']} tCO₂。")
        if not data.get(group):
            activities.append((category, "本期无发生额", "0", "—", "—", "—"))
            factors.append((category, "本期无发生额", "—", "—", "—"))
    tables = (
        _table("power-a1", "表 A.1　报告主体年度二氧化碳排放量", ("排放来源", "排放量（tCO₂）"), totals),
        _table("power-a2", "表 A.2　报告主体排放活动数据", ("排放源类别", "燃料或活动", "消耗量或购入量", "单位", "低位发热量", "热值单位"), activities),
        _table("power-a3", "表 A.3　报告主体排放因子和计算系数", ("排放源类别", "燃料或活动", "参数", "采用值", "单位"), factors),
    )
    if unlisted:
        tables += (_table("power-unlisted-sources", "未列燃料的参数来源（软件补充）",
                          ("实际燃料品种", "参数", "采用值", "单位", "资料名称及定位"), unlisted),)
    return (ReportSection("power-annex-a", "附录 A　发电企业排放报告数据", tables, tuple(calculations)),)
