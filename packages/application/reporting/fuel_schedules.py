"""Fuel schedules for editions with activity, heating value, carbon and oxidation columns."""
from decimal import Decimal, localcontext

from packages.standards.industry_formula import POLICY
from .tables import report_table
from .types import ReportSection


# The cold-store and oil/gas editions also request carbon per physical unit.
# Industrial sulphuric acid uses kgC/GJ. Cold stores use tC/TJ.
EDITIONS = {
    7: "B.2", 9: "B.2", 14: "B.2", 16: "B.2", 17: "B.2", 20: "B.2",
    43: "B.3", 47: "B.2", 48: "B.2", 50: "B.2", 54: "B.2",
}


def fuel_schedule(record, raw, trace, provenance):
    part = int(record.standard_id.split("_")[2])
    number = EDITIONS.get(part)
    tables = raw.get("adopted_input", {}).get("tables")
    if not number or not tables or not raw.get("header", {}).get("scope_confirmed"):
        return ()
    keys = [k for k in tables if k.startswith("fuel_") or k in {"gas_fuel", "mass_fuel"}]
    if not keys:
        return ()
    # A GJ-only receipt or an externally calculated total cannot establish physical consumption.
    # Leave that industry schedule open until its fuel analysis sheet is provided.
    if any(r.get("fuel") not in (None, "") for r in tables.get("verified_components", ())):
        return ()
    columns = ["燃料品种", "燃烧量（t 或 万 Nm³）"]
    if part in {16, 50}:
        columns += ["含碳量（tC/t 或 tC/万 Nm³）", "含碳量来源"]
    carbon_unit = {50: "tC/TJ", 54: "kgC/GJ"}.get(part, "tC/GJ")
    columns += ["低位发热量（GJ/t 或 GJ/万 Nm³）", "热值来源", f"单位热值含碳量（{carbon_unit}）"]
    if part == 54:
        columns += ["单位热值含碳量来源"]
    columns += ["碳氧化率（%）", "氧化率来源"]
    values, notes = [], []
    receipts = {(p.get("line_id"), p["key"]): p.get("source") for p in provenance.get("parameters", ())}
    results = {(r.get("source_key"), r.get("source_id")): r for r in trace["lines"]}
    for key in keys:
        for row in tables[key]:
            if part not in (7, 9, 14, 17, 20, 54) or key not in ("fuel_solid", "fuel_mass", "fuel_gas", "mass_fuel", "gas_fuel"):
                return ()
            result = results.get((key, row.get("id")))
            if result is None:
                return ()
            unit = "万 Nm³" if "gas" in key else "t"
            fallback = row.get("source_note") or "原始记录未注明"
            heat_key = "lhv" if part == 54 else "ncv"
            carbon_key = "carbon_per_gj" if part == 7 else "carbon"
            oxidation_key = "oxidation_pct" if part == 7 else "oxidation"
            quantity, heat, carbon, oxidation = (row.get("quantity", row.get("amount")), row[heat_key],
                                                 row[carbon_key], row[oxidation_key])
            name = row.get("label") or "燃料品种未注明"
            with localcontext(POLICY.context()):
                displayed_carbon = str(Decimal(carbon) * 1000) if part == 54 else carbon
            line = [name, f"{quantity} {unit}", heat, receipts.get((row["id"], heat_key)) or fallback, displayed_carbon]
            if part == 54:
                line.append(receipts.get((row["id"], carbon_key)) or fallback)
            line.extend((oxidation, receipts.get((row["id"], oxidation_key)) or fallback))
            values.append(line)
            notes.append(f"{name}　{quantity} × {heat} × {carbon} tC/GJ × {oxidation}/100 × 44/12 = {result['amount']} {result['unit']}")
    if not values:
        if any(r.get("component") == "fuel" or r.get("source_key") in keys for r in trace["lines"]):
            return ()
        values.append(("本期无化石燃料燃烧", "0", *(["—"] * (len(columns) - 2))))
        notes.append("依据本期企业核算边界确认、空燃料活动台账及正式核算分项。本期未采用燃料参数。")
    result = report_table("fuel-activity", f"表 {number}　化石燃料燃烧活动数据和排放因子",
                    tuple(columns), values, tuple(notes))
    return (ReportSection("fuel-schedule", "燃料燃烧附表", (result,)),)
