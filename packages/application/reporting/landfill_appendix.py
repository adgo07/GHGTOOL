"""GB/T 32151.49—2026 Annex F, using the archived annual methane balance."""
from decimal import Decimal, localcontext

from packages.standards.industry_formula import POLICY
from .tables import report_table
from .types import ReportSection


def landfill_summary(record, raw, trace):
    tables = raw.get("adopted_input", {}).get("tables", {})
    methane = tables.get("landfill_methane")
    if not methane:
        return ()
    rows, notes = [], []
    generated = emitted = Decimal(0)
    lines = trace["lines"]
    with localcontext(POLICY.context()):
        for row in methane:
            amount, flare, power, heat, purified, oxidation = (
                Decimal(row[k]) for k in ("generated", "flared", "power", "heat", "purified", "oxidation"))
            mass = (amount - flare - power - heat - purified) * (1 - oxidation)
            generated += amount
            emitted += mass
            basis = row.get("generation_basis") or "原记录未注明"
            notes.append(f"{row.get('label') or '填埋气'}　({amount} − {flare} − {power} − {heat} − {purified}) × (1 − {oxidation}) = {mass} tCH₄。GWP 为 {row['gwp']}。年度甲烷产生量依据为{basis}。")
        categories = {key: sum((Decimal(line["amount"]) for line in lines if line.get("component") == key), Decimal(0))
                      for key in ("landfill", "power_in", "power_out", "heat_in", "heat_out", "fuel")}
        if sum(categories.values()) != record.calculation_result.total_amount:
            return ()
    rows.extend((("核算年甲烷产生量", generated, "tCH₄"), ("核算年甲烷排放量", emitted, "tCH₄"),
                 ("甲烷排放的二氧化碳当量", categories["landfill"], "tCO₂e")))
    for key, label in (("power_in", "购入电力"), ("power_out", "输出电力"), ("heat_in", "购入热力"), ("heat_out", "输出热力")):
        rows.append((label + "产生的排放", categories[key], "tCO₂"))
    fuel = [(line["label"], line["amount"], "tCO₂") for line in lines if line.get("component") == "fuel"]
    rows.extend(fuel or [("燃料燃烧产生的排放", 0, "tCO₂")])
    rows.append(("企业温室气体排放总量", record.calculation_result.total_amount, record.calculation_result.total_unit))
    result = report_table("landfill-summary", "表 1　报告主体年度温室气体排放量汇总表",
                    ("排放项目", "数量", "单位"), rows, tuple(notes))
    return (ReportSection("landfill-annex", "填埋处理企业排放附表", (result,)),)
