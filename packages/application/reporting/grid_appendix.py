"""Project the electric-grid report appendix from the saved calculation evidence."""
from itertools import zip_longest

from .types import ReportCell, ReportRow, ReportSection, ReportTable


def _table(key, title, columns, rows):
    return ReportTable(key, title, columns, tuple(
        ReportRow(tuple(ReportCell(str(value)) for value in row)) for row in rows
    ))


def grid_appendix(record, raw, trace, provenance):
    data = raw.get("adopted_input", {})
    detail = trace.get("trace", {})
    required = {"sf6_events", "on_grid_mwh", "imports_mwh", "exports_mwh", "sales_mwh"}
    if not isinstance(detail, dict) or not required.issubset(data) or not {"loss_mwh", "released_sf6_kg"}.issubset(detail):
        return ()
    lines = {line.get("key"): line for line in trace["lines"]}
    params = {item["key"]: item for item in provenance.get("parameters", ()) if item.get("key")}
    if not {"sf6", "grid_loss"}.issubset(lines) or not {"electricity_factor", "sf6_gwp", "co2_gwp"}.issubset(params):
        return ()
    sf6, loss = lines["sf6"]["amount"], lines["grid_loss"]["amount"]
    total = str(record.calculation_result.total_amount)
    results = _table("grid-a1", "表 A.1　年度温室气体排放量", ("排放项目", "排放量（tCO₂e）"),
                     (("企业总量", total), ("六氟化硫设备检修与退役", sf6), ("输配电损失", loss)))
    event_columns = ("检修设备", "设备总容量（kg）", "实际回收量（kg）", "退役设备", "设备总容量（kg）", "实际回收量（kg）")
    def events(kind):
        return [(e["equipment"], e["capacity_kg"], e["recovered_kg"]) for e in data["sf6_events"] if e["kind"] == kind]
    event_rows = [(*repair, *retired) for repair, retired in zip_longest(events("REPAIR"), events("RETIREMENT"),
                                                                        fillvalue=("—", "—", "—"))]
    activity_rows = event_rows
    power_rows = (("电厂上网电量", data["on_grid_mwh"]), ("自外省输入电量", data["imports_mwh"]),
                  ("向外省输出电量", data["exports_mwh"]), ("售电量", data["sales_mwh"]),
                  ("输配电损失电量", detail["loss_mwh"]))
    merges = []
    for label, amount in power_rows:
        index = len(activity_rows)
        activity_rows.append((label + "（MWh）", "", "", amount, "", ""))
        merges.extend(((index, 0, index, 2), (index, 3, index, 5)))
    activity = ReportTable("grid-a2", "表 A.2　报告主体活动数据", event_columns,
                           tuple(ReportRow(tuple(ReportCell(str(v)) for v in row)) for row in activity_rows),
                           body_merges=tuple(merges))
    factor = params["electricity_factor"]
    source = "；".join(dict.fromkeys(str(factor[k]) for k in
                                  ("source_note", "source", "location", "publication_source_url") if factor.get(k)))
    factors = _table("grid-a3", "表 A.3　排放因子", ("参数", "采用值", "单位", "来源"),
                     (("输配电损失电力排放因子", factor["value"], factor["unit"], source or "原记录未注明"),))
    steps = (
        f"六氟化硫：各检修和退役事件的设备容量减实际回收量，合计 {detail['released_sf6_kg']} kg。"
        f"折算排放量为 {detail['released_sf6_kg']} ÷ 1000 × {params['sf6_gwp']['value']} = {sf6} tCO₂e。",
        f"输配电损失电量：{data['on_grid_mwh']} + {data['imports_mwh']} − {data['exports_mwh']} − "
        f"{data['sales_mwh']} = {detail['loss_mwh']} MWh。",
        f"线损排放量：{detail['loss_mwh']} × {factor['value']} × {params['co2_gwp']['value']} = {loss} tCO₂e。",
        f"年度排放量：({sf6}) + ({loss}) = {total} tCO₂e。",
    )
    return (ReportSection("grid-annex-a", "附录 A　电网企业报告数据", (results, activity, factors), steps),)
