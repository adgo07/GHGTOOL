"""External emissions and declarations on the software supplement sheet."""
from __future__ import annotations

from packages.standards.carbon_material_external_co2 import ExternalCO2Input

from .ingress import ImportMessage
from .templates import template_capabilities


def parse_external(workbook, reader, errors, warnings, template_version):
    if not template_capabilities(template_version).external_supplement:
        return None, False, False
    sheet = workbook["软件补充"]
    for coordinate in ("B4", "B5", "B6", "B10", "B11"):
        if sheet[coordinate].data_type == "f":
            errors.append(ImportMessage("EXB01_FORMULA_REJECTED", "软件补充输入不接受Excel公式，请填写固定内容。", f"软件补充!{coordinate}", "软件补充"))
    include = sheet["B4"].value
    if sheet["B4"].data_type != "f" and include not in {"纳入", "不纳入"}:
        errors.append(ImportMessage("EXB01_EXTERNAL_CHOICE", "请选择纳入或不纳入。", "软件补充!B4", "是否纳入"))
    declarations = []
    for coordinate in ("B10", "B11"):
        value = sheet[coordinate].value
        if sheet[coordinate].data_type != "f" and value not in {None, "", "未声明", "有"}:
            errors.append(ImportMessage("EXB01_EXTERNAL_DECLARATION", "活动声明请选择未声明或有。", f"软件补充!{coordinate}", "活动声明"))
        declarations.append(value == "有")
    raw = sheet["B5"].value
    if sheet["B5"].data_type != "f":
        if include == "纳入":
            reader.number(workbook, "软件补充", "B5", errors, required=False, field_label="外部CO₂排放量")
        elif raw is not None:
            reader.observe_unused(workbook, "软件补充", "B5", warnings, field_label="外部CO₂草稿")
    # Numerical cells use the OOXML lexical value, avoiding float round-trips.
    # Inactive text is an editable draft and is not numerically validated.
    amount = reader.numeric_lexemes.get(("软件补充", "B5")) if sheet["B5"].data_type == "n" and raw is not None else raw
    if amount is not None and not isinstance(amount, str):
        errors.append(ImportMessage("EXB01_EXTERNAL_AMOUNT", "补充量必须为十进制数或文本草稿。", "软件补充!B5", "外部CO₂排放量"))
        amount = str(amount)
    label = sheet["B6"].value
    if label is not None and not isinstance(label, str):
        errors.append(ImportMessage("EXB01_EXTERNAL_LABEL", "简称须为文本。", "软件补充!B6", "简称"))
        label = str(label)
    return ExternalCO2Input(included=include == "纳入", amount_lexeme=amount, label=label), *declarations
