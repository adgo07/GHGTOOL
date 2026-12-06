"""Report appendix shared by the forging and stamping editions."""
from dataclasses import replace
from decimal import Decimal, localcontext

from packages.standards.industry_formula import POLICY
from .tables import report_table
from .supplementary import IDENTITY_APPENDIX_FIELDS
from .types import ReportSection


def forming_appendix(record, raw, trace, supplementary):
    data = raw.get("adopted_input", {})
    if not data.get("scope_confirmed") or "tables" not in data:
        return ()
    details = data["tables"]
    stamping = record.standard_id == "gbt_32151_51_2025"
    pkey, hkey = ("power_in", "heat_in") if stamping else ("bought_power", "bought_heat")
    fields = dict(IDENTITY_APPENDIX_FIELDS)
    fields.update(enterprise_name="企业名称", industry="所属行业", social_credit_code="统一社会信用代码",
                  legal_representative="法定代表人", contact_person="联系人", phone="联系人电话",
                  products_and_process="企业主要产品或服务")
    order = ("enterprise_name", "industry", "industry_code", "social_credit_code", "registered_address", "office_address",
             "legal_representative", "legal_phone", "legal_fax", "legal_mail", "legal_postcode", "supervisor",
             "supervisor_phone", "emissions_department", "department_head", "department_phone", "department_mobile",
             "department_email", "department_fax", "contact_person", "phone", "contact_mobile", "contact_email",
             "contact_fax", "contact_mail", "contact_postcode", "products_and_process", "report_boundary", "boundary_changes")
    identity = report_table("forming-b1", "表 B.1　报告主体基本信息", ("信息项", "内容"),
                      [(fields[k], supplementary.get(k) or "本次导出未提供") for k in order])
    summary = []
    for key, title in (("fuel", "化石燃料燃烧"), (pkey, "购入电力"), (hkey, "购入热力")):
        groups = {r["group"] for r in trace["lines"] if r.get("component") == key}
        if len(groups) > 1 or not groups.issubset(trace["subtotals"]):
            return ()
        summary.append((title, trace["subtotals"][next(iter(groups))] if groups else "0"))
    summary.extend((("不包括购入电力和热力的总量", summary[0][1]),
                    ("包括购入电力和热力的总量", str(record.calculation_result.total_amount))))
    annex = [identity, report_table("forming-b2", "表 B.2　年度排放量汇总表", ("排放源类别", "排放量（tCO₂）"), summary)]
    lines = {(r.get("source_key"), r.get("source_id")): r for r in trace["lines"]}
    def pending(key):
        return any(r.get(key) not in ("", None) for r in details.get("verified_components", ()))
    fuel_rows = []
    for key in ("fuel_mass", "fuel_gas", "fuel_heat", "fuel_from_energy"):
        for i, r in enumerate(details.get(key, ()), 1):
            label = r.get("label") or f"燃料第 {i} 行"
            line = lines.get((key, r.get("id")), {})
            qty = r.get("quantity", r.get("amount"))
            if key in ("fuel_mass", "fuel_gas"):
                with localcontext(POLICY.context()):
                    energy = Decimal(qty) * Decimal(r["ncv"])
                    factor = Decimal(r["carbon"]) * Decimal(r["oxidation"]) / 100 * 44 / 12
                unit = "t" if key == "fuel_mass" else "万Nm³"
                fuel_rows.append((label, f"{qty} {unit}", r["ncv"], str(energy), r["carbon"], r["oxidation"],
                                  "44/12", str(factor), line.get("amount", "原记录未保存")))
            else:
                fuel_rows.append((label, "见燃料底表", "见燃料底表", qty, "见燃料底表", "见燃料底表",
                                  "44/12", r["factor"], line.get("amount", "原记录未保存")))
    if pending("fuel"):
        fuel_rows.append(("外部已核分项，见核算底表", *("—",) * 8))
    fuel = report_table("forming-b3", "表 B.3　化石燃料燃烧活动数据及排放因子",
                  ("燃料类型", "消耗量", "低位发热量（GJ/计量单位）", "活动数据（GJ）", "单位热值含碳量（tC/GJ）",
                   "碳氧化率（%）", "CO₂与碳的质量比", "排放因子（tCO₂/GJ）", "排放量（tCO₂）"),
                  fuel_rows or [("本期无燃料燃烧", *("—",) * 8)])
    annex.append(replace(fuel, landscape=True))
    for number, key, name, unit in ((4, pkey, "电力", "MWh"), (5, hkey, "热力", "GJ")):
        rows = [(r.get("label") or "计量记录", r.get("quantity", r.get("amount", "见折热明细")),
                 r["factor"], lines.get((key, r.get("id")), {}).get("amount", "原记录未保存"))
                for r in details.get(key, ())]
        if pending(key):
            rows.append(("外部已核分项，见核算底表", "—", "—", "—"))
        annex.append(report_table(f"forming-b{number}", f"表 B.{number}　购入{name}对应的活动数据及排放因子",
                            ("计量项", f"购入量（{unit}）", f"排放因子（tCO₂/{unit}）", "排放量（tCO₂）"),
                            rows or [("本期无购入", "0", "—", "0")]))
    annex.append(report_table("forming-b6", "表 B.6　报告真实性声明", ("项目", "声明与签署"), (
        ("声明", "本排放报告完整和真实。报告中的信息与实际情况不符的，本单位愿负相应的法律责任，并承担由此产生的一切后果。特此声明。"),
        ("法定代表人或授权代表签字／签章", "________________"), ("企业／单位盖章", "________________"),
        ("签署日期", "______ 年 ____ 月 ____ 日"),
    )))
    return (ReportSection("forming-annex", "附录 B　报告主体信息、排放数据与声明", tuple(annex)),)
