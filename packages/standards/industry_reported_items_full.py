"""Standard-specific disclosures for the full annual product."""

from .industry_reported_items import ReportedItem, upstream

def green(clause, label="外购绿色电力用量"):
    return ReportedItem("disclosure_green_power", label, "MWh", clause)


def ccus(clause, unit="tCO₂"):
    return ReportedItem("disclosure_ccus", "碳捕集利用与封存等范围外减排量", unit, clause, "核算方法")


def outsourced_note(clause):
    return ReportedItem("disclosure_outsourcing_note", "外包工序说明", "", clause, "外包工序及活动说明")


SMELTING_DISCLOSURES = (
    ReportedItem("disclosure_ccus", "碳捕集利用与封存、碳汇等减排量", "tCO₂", "4.1.6、8.6"),
    ReportedItem("disclosure_outsourcing", "外包活动排放量", "tCO₂", "4.1.6、8.6"),
    ReportedItem("disclosure_biomass", "生物质燃料排放量", "tCO₂", "4.1.6、8.6"),
    ReportedItem("disclosure_energy_medium", "外购耗能工质排放量", "tCO₂", "4.1.6、8.6"),
)

SULFURIC_ACID_SURPLUS_METHOD = "硫酸生产余热的排放因子为零"


DISCLOSURES_BY_STANDARD = {
    "gbt_32151_7_2023": (ccus("4.1.1、8.3.4"), ReportedItem(
        "disclosure_production_green_power", "平板玻璃生产使用的外购绿电量", "MWh", "4.1.2、8.5",
        "对应生产线或生产边界")),
    "gbt_32151_8_2023": (ccus("4.1.1、8.3.4"), ReportedItem(
        "disclosure_production_green_power", "熟料生产使用的外购绿电量", "MWh", "4.1.2、8.5",
        "对应生产线或生产边界")),
    "gbt_32151_9_2023": (
        green("4.1、8.6"), ccus("4.1、8.6"), outsourced_note("4.1、8.6"),
        ReportedItem("disclosure_kiln", "窑炉烧成工序排放量（不含过程排放）", "tCO₂", "8.6"),
    ),
    "gbt_32151_14_2023": (
        green("4.1、8.6"),
        ReportedItem("disclosure_green_power_emission", "绿色电力对应的排放量", "tCO₂", "8.3"),
    ),
    "gbt_32151_20_2024": (green("4.1.2、8.6"),),
    "gbt_32151_28_2024": (green("8.6"),),
    "gbt_32151_29_2024": (green("8.6"),),
    "gbt_32151_37_2024": (
        green("8.6、附录 F.2"),
        ReportedItem("disclosure_biomass", "生物质燃料燃烧排放量", "tCO₂", "5.1.2"),
    ),
    "gbt_32151_38_2024": (
        upstream("5.1.4、8.6.1"),
        ReportedItem("disclosure_carbon_removal", "碳清除或碳吸收量", "tCO₂", "5.1.5、8.6.2", "核算或计量方法"),
    ),
    "gbt_32151_42_2024": SMELTING_DISCLOSURES,
    "gbt_32151_43_2024": SMELTING_DISCLOSURES,
    "gbt_32151_44_2024": SMELTING_DISCLOSURES,
    "gbt_32151_45_2024": (green("4.1、8.6"),),
    "gbt_32151_46_2024": (green("4.1、8.6"),),
    "gbt_32151_47_2024": (green("第 4 章"),),
    "gbt_32151_50_2025": (
        green("8.6"), outsourced_note("8.6"), ccus("8.6", "tCO₂e"),
    ),
    "gbt_32151_51_2025": (green("6.2.3、8.3、附录 D", "外购非化石能源电力用量"),),
    "gbt_32151_52_2025": (green("第 4 章"),),
    "gbt_32151_54_2025": (
        ReportedItem("disclosure_green_power", "使用绿电或购买绿证对应的电量", "MWh", "8.6.1", "使用绿电或购买绿证情况"),
        ReportedItem("disclosure_surplus_power", "输出硫酸生产余热发电量", "MWh", "6.2.6 式（9）、8.6.2",
                     zero_emissions_method=SULFURIC_ACID_SURPLUS_METHOD),
        ReportedItem("disclosure_surplus_steam", "输出硫酸生产余热蒸汽热量", "GJ", "6.2.6 式（10）、8.6.2",
                     zero_emissions_method=SULFURIC_ACID_SURPLUS_METHOD),
    ),
}
