"""Shared wording for annual input on screen and in Excel."""

from packages.standards.industry_factor_policy import (
    ALTERNATIVE_FUEL_HEAT,
    BASIS_EXAMPLES_LABEL,
    CHEMICAL,
    COAL,
    FACTOR_BASIS_SUFFIX,
    LIVESTOCK,
    factor_basis_examples,
)
from packages.standards.industry_input_values import SCOPE_CONFIRMATION
from packages.standards.power_fuel_reference import FIELDS as POWER_FUEL_FIELDS, UNLISTED_BASIS_EXAMPLE


ACTIVITY_ROWS_HINT = "每行填一笔活动。未发生的活动整行留空，实际值为零时填 0。"
ROW_DETAILS_HINT = "明细编号和名称选填，编号留空时自动生成。"
ROW_SOURCE_HINT = "本笔活动凭证选填，可记录计量单、台账等。采用因子的来源填在对应的取值依据栏。"
OTHER_SECTOR_QUESTION = "是否存在本标准未覆盖的其他行业活动"
ENTERPRISE_NAME_HINT = "企业名称填写报告主体名称（法人企业或独立核算单位），可留空。"
GUIDE_SHEET = "填写说明"
POWER_FUEL_BASIS_HINT = f"表 B.1 未列燃料填写“{UNLISTED_BASIS_EXAMPLE}”。"

_ROW_DETAILS_LABELS = {
    ("id", "明细编号（选填）"): "明细编号",
    ("label", "明细名称（选填）"): "明细名称",
    ("label", "名称（选填）"): "明细名称",
    ("source_note", "来源说明（选填）"): "本笔活动凭证",
}


def optional_id(field):
    return field[:2] == ("id", "明细编号（选填）")


def annual_field_label(field):
    key, label, unit = field
    label = _ROW_DETAILS_LABELS.get((key, label), label)
    if key == "scope_confirmed":
        label = SCOPE_CONFIRMATION
    elif key in {"other_sector_sources", "has_other_standard_emissions"}:
        label = OTHER_SECTOR_QUESTION
        if key == "other_sector_sources":
            unit = "有/无"
    elif key == "other_activity_note":
        label = "其他行业活动说明（选填）"
    elif key == "unit_id":
        label = "核算单元名称"
    elif key == "gwp":
        label = label.split("（选填，缺省 ", 1)[0]
    label = label.replace("本标准状态", "本标准规定的状态").replace("标况", "标准状态")
    unit = unit.replace("万 Nm³", "万Nm³").replace("万 m³", "万m³").replace("千标 m³", "千标准立方米")
    if unit == "文字":
        unit = ""
    return f"{label}（{unit}）" if unit else label


def factor_column_examples(standard, table, field, fields):
    key = field[0].removesuffix(FACTOR_BASIS_SUFFIX)
    if (standard == "gbt_32151_1_2015" and table in {"annual_solid", "annual_gas"}
            and key in POWER_FUEL_FIELDS):
        return (UNLISTED_BASIS_EXAMPLE,)
    _, _, unit = next(item for item in fields if item[0] == key)
    return factor_basis_examples(standard, table, key, unit)


def factor_column_help(standard, table, field, fields):
    examples = factor_column_examples(standard, table, field, fields)
    if examples == (UNLISTED_BASIS_EXAMPLE,):
        return POWER_FUEL_BASIS_HINT
    guidance = f"{BASIS_EXAMPLES_LABEL}：{'／'.join(examples)}"
    if standard == COAL and table == "mines" and field[0] == f"ch4_factor{FACTOR_BASIS_SUFFIX}":
        return f"井工矿仅可使用实测或矿井鉴定。\n{guidance}"
    return guidance


def table_guidance(standard, table):
    if standard == "gbt_32151_8_2023":
        if table in {"clinker", "clinker_inventory"}:
            return "同一生产线的同一笔熟料产量，实测法与消耗、出厂及库存校核法择一填报。"
        if table == ALTERNATIVE_FUEL_HEAT:
            return "同一笔替代燃料用量按热量或质量择一填报。热量法按国家库取因子时，取值依据填“国家库”。"
        if table == "alternative_fuel_mass":
            return "同一笔替代燃料用量按热量或质量择一填报。"
    if standard == LIVESTOCK and table.startswith("enteric__"):
        return "同一批动物的肠道甲烷选择一种方法填报。"
    if standard == CHEMICAL:
        if table == "carbonate":
            return "按国家库取碳酸盐分解因子时，先选择本笔实际碳酸盐组分，再填写“国家库”。"
        if table == "adipic_n2o":
            return "按国家库取己二酸生成因子时，先选择本笔实际生产工艺，再填写“国家库”。"
    return ""


def gwp_guidance(spec):
    defaults = {}
    for _, fields in spec["tables"].values():
        for key, label, _ in fields:
            name, _, value = label.partition("（选填，缺省 ")
            if key == "gwp" and value:
                defaults[name.removesuffix(" 全球变暖潜势")] = value.removesuffix("）")
    if not defaults:
        return ""
    values = "、".join(f"{name}取 {value}" for name, value in defaults.items())
    return f"全球变暖潜势可留空，留空时{values}。"


def ordinary_column_help(field):
    key, label, _ = field
    if key == "unit_id":
        return "多个核算单元分别填写名称，只有一个核算单元时可留空。"
    if "收到基" in label:
        return "按物料收到时的状态取值，包含全水分。"
    if "低位发热量" in label:
        return "低位发热量即低位热值，计量基准应与本行活动量一致。"
    if "净消耗量" in label:
        return "按本年度实际消耗量填报，库存增加部分不计入消耗量。"
    return ""
