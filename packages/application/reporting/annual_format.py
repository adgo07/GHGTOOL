"""Arrange frozen annual report material in the order of each edition's report appendix."""
from functools import lru_cache
from importlib.resources import files
import json

from .types import ReportCell, ReportRow, ReportSection, ReportTable

CHECKED_SIGNATURE_EDITIONS = {"gbt_32151_1_2015", "gbt_32151_2_2015", "gbt_32151_8_2023"}


@lru_cache(maxsize=1)
def report_formats():
    source = files(__package__).joinpath("industry_report_formats.json")
    return json.loads(source.read_text(encoding="utf-8"))


def arrange_annual_report(standard_id, sections, info, supplementary):
    profile = report_formats()[standard_id]
    headings = profile["sections"]
    data = {section.section_id: section for section in sections}
    summary = data["enterprise"].tables
    basic = ReportTable("report-identity", "报告主体信息", ("项目", "内容"),
                        tuple(ReportRow((ReportCell(name), ReportCell(str(value)))) for name, value in info))
    ordered = [ReportSection("basic", "一、" + headings[0], (basic,))]
    evidence = tuple(str(supplementary.get("activity_evidence_index") or "").splitlines())
    extra = tuple(str(supplementary.get("supplementary_note") or "").splitlines())

    def tables(key):
        section = data.get(key)
        return section.tables if section else ()

    production = standard_id in {"gbt_32151_7_2023", "gbt_32151_8_2023"}
    if production:
        unit_tables = tuple(t for t in summary if t.table_id in {"production", "units"})
        enterprise = tuple(t for t in summary if t not in unit_tables)
        ordered.append(ReportSection("enterprise", "二、" + headings[1], enterprise))
        ordered.append(ReportSection("inputs", "企业层级活动数据及来源", tables("inputs"), evidence))
        ordered.append(ReportSection("parameters", "企业层级采用参数及来源", tables("parameters")))
        notes = () if unit_tables else ("本次记录未保存生产层级结果。",)
        ordered.append(ReportSection("production", "三、" + headings[2], unit_tables, notes))
        ordered.append(ReportSection("other", "四、" + headings[3], (), extra))
    else:
        ordered.append(ReportSection("enterprise", "二、" + headings[1], summary))
        ordered.append(ReportSection("inputs", "三、" + headings[2], tables("inputs"), evidence))
        ordered.append(ReportSection("parameters", "四、" + headings[3], tables("parameters")))
        if len(headings) == 5:
            ordered.append(ReportSection("other", "五、" + headings[4], (), extra))
        elif extra:
            ordered.append(ReportSection("other", "补充说明", (), extra))

    external = supplementary.get("external_calculation_sheet")
    if external:
        ordered.append(ReportSection("external-calculation", "编制人补充的分项计算底表说明", (), tuple(str(external).splitlines())))
    if standard_id in CHECKED_SIGNATURE_EDITIONS:
        ordered.append(ReportSection("signature", "报告签署（由报告主体确认）", (), (
            "本企业承诺对本报告的真实性负责。",
            f"{profile['signatory']}签字 ________________",
            "日期 ______ 年 ____ 月 ____ 日",
        )))
    for key in ("power-annex-a", "grid-annex-a", "cement-annex-b", "magnesium-annex", "aluminium-annex",
                "energy-annex", "forming-annex", "ceramic-annex", "component-summary", "fuel-schedule",
                "refrigerant-annex", "landfill-annex", "transfer-schedules", "calculation"):
        if key in data:
            ordered.append(data[key])
    observed = {
        table.title.split()[1] for section in ordered for table in section.tables
        if table.title.startswith("表 ") and len(table.title.split()) >= 2
    }
    missing = tuple(number for number in profile["tables"] if number not in observed)
    if missing:
        annex = profile["appendix"]
        ordered.append(ReportSection("pending-annexes", "待补充的报告附表", (), (
            f"依照本版次附录 {annex}，本编制稿尚缺表 {', '.join(missing)}。请根据企业原始资料补充。",
        )))
    return tuple(ordered)
