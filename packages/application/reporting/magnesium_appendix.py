"""GB/T 32151.3—2015 A.1–A.3, projected from the frozen enterprise boundary."""
from .tables import report_table
from .types import ReportSection


def magnesium_appendix(record, raw, trace):
    adopted = raw.get("adopted_input", {})
    if not adopted.get("scope_confirmed") or "tables" not in adopted:
        return ()
    tables = adopted["tables"]
    categories = {"fuel": "燃料燃烧", "feedstock": "能源作为原材料", "process": "过程排放",
                  "bought_power": "购入电力", "bought_heat": "购入热力", "sold_power": "输出电力", "sold_heat": "输出热力"}
    totals = [("企业二氧化碳排放量总计", str(record.calculation_result.total_amount))]
    activity, factors, steps = [], [], []
    result_lines = {(line.get("source_key"), line.get("source_id")): line for line in trace["lines"]}
    for key, caption in categories.items():
        groups = {line["group"] for line in trace["lines"] if line.get("component") == key}
        if len(groups) > 1 or not groups.issubset(trace["subtotals"]):
            return ()
        totals.append((caption, trace["subtotals"][next(iter(groups))] if groups else "0"))
        if not groups:
            activity.append((caption, "本期无该项活动", "—", "—", "—"))
            factors.append((caption, "本期无该项活动", "—", "—"))
    for key, rows in tables.items():
        for i, row in enumerate(rows, 1):
            if key == "verified_components":
                for cat, caption in categories.items():
                    if row.get(cat) not in ("", None):
                        activity.append((caption, "外部已核分项，见补录底表", "—", "—", "—"))
                        factors.append((caption, "见该分项原始底表", "—", "—"))
                continue
            line = result_lines.get((key, row.get("id")))
            if not line:
                continue
            label = row.get("label") or line["label"]
            group = categories[line["component"]]
            quantity = row["quantity"]
            if key in ("fuel_mass", "fuel_gas"):
                unit = "t" if key == "fuel_mass" else "万Nm³"
                activity.append((group, label, quantity, unit, row["ncv"]))
                factors.extend(((label, "单位热值含碳量", row["carbon"], "tC/GJ"),
                                (label, "碳氧化率", row["oxidation"], "%")))
                expr = f"{quantity} × {row['ncv']} × {row['carbon']} × {row['oxidation']}/100 × 44/12"
            else:
                unit = {"fuel_from_energy": "GJ", "own_ferrosilicon": "tFeSi", "dolomite": "t", "dolomite_adopted": "t",
                        "bought_power": "MWh", "sold_power": "MWh", "bought_heat": "GJ", "sold_heat": "GJ"}[key]
                activity.append((group, label, quantity, unit, "—"))
                factors.append((label, "硅铁生产消耗兰炭的排放因子" if key == "own_ferrosilicon" else "采用的排放因子",
                                row["factor"], "tCO₂/" + unit))
                if key == "dolomite":
                    factors.append((label, "白云石平均纯度", row["fraction"], "%"))
                    expr = f"{quantity} × {row['fraction']}/100 × {row['factor']}"
                else:
                    sign = "−" if key.startswith("sold_") else ""
                    expr = f"{sign}{quantity} × {row['factor']}"
            steps.append(f"{label}（{line['clause']}）：{expr} = {line['amount']} {line['unit']}。")
    return (ReportSection("magnesium-annex", "附录 A　镁冶炼企业年度报告数据", (
        report_table("magnesium-a1", "表 A.1　年度二氧化碳排放量汇总表", ("排放源类别", "合计（tCO₂）"), totals),
        report_table("magnesium-a2", "表 A.2　报告主体活动数据一览表", ("排放源类别", "燃料品种或参数", "数量", "计量单位", "低位发热量（GJ/计量单位）"), activity),
        report_table("magnesium-a3", "表 A.3　报告主体排放因子相关数据一览表", ("排放源或活动", "参数", "量值", "单位"), factors),
    ), tuple(steps)),)
