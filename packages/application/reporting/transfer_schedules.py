"""Electricity and heat schedules for editions with separate purchased/exported energy tables."""
from .annual_format import report_formats
from .tables import report_table
from .types import ReportSection


FLOWS = {
    "power": (("bought_power", "power_in", "purchased_power", "nonfossil_power"), ("sold_power", "power_out", "exported_power")),
    "heat": (("bought_heat", "heat_in", "purchased_heat", "bought_hot_water", "bought_steam_known",
              "bought_steam_saturated", "bought_steam_superheated"),
             ("sold_heat", "heat_out", "exported_heat", "sold_hot_water", "sold_steam_known", "sold_steam_saturated",
              "sold_steam_superheated")),
}


def transfer_schedules(record, raw, trace, provenance):
    config = report_formats()[record.standard_id].get("transfers")
    if not config:
        return ()
    adopted = raw.get("adopted_input", {})
    if not raw.get("header", {}).get("scope_confirmed"):
        return ()
    tables = adopted.get("tables", {})
    activity_rows = {(row.get("source"), row.get("activity_id")): row.get("values", {})
                     for row in adopted.get("rows", ())}
    by_source = {(key, row["id"]): row for key, rows in tables.items() for row in rows if row.get("id")}
    parameters = {}
    for param in provenance.get("parameters", ()):
        identifier = param.get("line_id") or param.get("activity_id")
        if identifier:
            parameters.setdefault(identifier, {})[param["key"]] = param
    schedules = []
    for kind, number, directions in config:
        name, unit = ("电力", "MWh") if kind == "power" else ("热力", "GJ")
        values = []
        notes = []
        for direction_index, keys in enumerate(FLOWS[kind]):
            if direction_index == 1 and directions == "in":
                continue
            action = "购入" if direction_index == 0 else "输出"
            used = False
            counts = {}
            for line in trace["lines"]:
                key = line.get("source_key") or ""
                if key not in keys and line.get("component") not in keys:
                    continue
                used = True
                identity = line.get("source_id") or line.get("activity_id") or line.get("id")
                source_row = by_source.get((key, identity), activity_rows.get((key, identity), {}))
                index = counts.get(key, 0)
                counts[key] = index + 1
                if not source_row and index < len(tables.get(key, ())):
                    candidate = tables[key][index]
                    if not candidate.get("id"):
                        source_row = candidate
                params = parameters.get(line.get("id") or identity, {})
                thermal = kind == "heat" and ("steam" in key or "hot_water" in key or source_row.get("heat_method"))
                quantity = params.get("heat_gj", {}).get("value") if thermal else None
                detail = trace.get("trace") or ()
                if isinstance(detail, list):
                    for event in detail:
                        if event.get("activity") == identity and event.get("unit") == unit:
                            quantity = event.get("physical_amount")
                            break
                if quantity is None and not thermal:
                    quantity = next((source_row[k] for k in ("energy", "amount", "quantity", "electricity")
                                     if source_row.get(k) not in (None, "")), None)
                factor = source_row.get("factor", params.get("factor", {}).get("value"))
                caption = source_row.get("power_category") or line.get("label") or action
                values.append((action, caption, quantity if quantity is not None else "见活动底表",
                               factor if factor is not None else "见因子底表", line["amount"], line["unit"]))
                if quantity is not None and factor not in (None, ""):
                    sign = "−" if direction_index == 1 else ""
                    notes.append(f"{caption}：{sign}({quantity} × {factor}) = {line['amount']} {line['unit']}。")
            if not used:
                values.append((action, "本期无该方向的核算分项", "—", "—", "—", "—"))
        schedules.append(report_table(f"transfer-{kind}", f"表 {number}　{'购入' if directions == 'in' else '购入和输出'}{name}活动数据及排放因子",
                                ("方向", "活动或计量点", f"{name}量（{unit}）", f"排放因子（tCO₂/{unit}）",
                                 "计入企业合计的排放量", "排放单位"), values, footnotes=tuple(notes)))
    return (ReportSection("transfer-schedules", "购入和输出能源附表", tuple(schedules)),)
