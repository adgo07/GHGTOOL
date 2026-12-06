"""Project a filling guide onto the v11 master without re-saving its input tables."""

import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
RESOURCES = ROOT / "resources/excel_templates"
SOURCE = RESOURCES / "gb_t_32151_34_2024_appendix_b_v11.xlsx"
TARGET = RESOURCES / "gb_t_32151_34_2024_appendix_b_v12.xlsx"
SOURCE_SHA256 = "b1e843a1eb8980c5a9bf4ee11d5b2369abcb89ebf4ca5b8659d8cccaefd166c4"

SPREADSHEET_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
OFFICE_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WORKSHEET_PATH = "xl/worksheets/sheet11.xml"
GUIDE_REL_ID = "rIdFillingGuide"
FOOTERS = {
    2: (20, 21),
    3: (12, 13, 14),
    4: (12, 13, 14),
    5: (11, 12, 13),
    6: (8,),
    7: (9,),
    9: (6, 7),
}

# Each row is sized for its displayed text at the retained template font size.
GUIDE_ROWS = (
    ("炭素材料生产企业 Excel 填写说明", 30),
    ("通用填报", 23),
    ("请用当前模板新填报。旧版附录 B 模板仅供兼容读取已填工作簿。保留工作表名称、顺序和表头。", 30),
    ("B.1 为汇总表。填写 B.2 至 B.9 中适用的活动数据，结果栏留空；需加行时，在相应表的脚注或填写指引上方增加明细。", 34),
    ("在软件中选择填写后的工作簿并补充核算信息，再点击“检查并预览工作簿”。预览阶段不会生成记录。确认数据并保存项目后，点击“核算并生成记录”。", 38),
    ("B.2 化石燃料燃烧", 23),
    ("含碳量按热值计算时选“计算值”；直接输入含碳量时，按实际来源选“实测值”或“直接计算值”。填写燃料消耗量和单位。", 35),
    ("低位发热量、单位热值含碳量及碳氧化率按所选来源填写。选择适用缺省值时数值栏留空，由软件核对；自定义燃料不能使用目录缺省值。", 37),
    ("B.3 至 B.5 工序物料", 23),
    ("同一工序同一物料的碳与挥发分行应使用相同的物料序号、名称、活动数据、基准、收到基水分和换算方法。新增物料用独立序号，新增工序用独立名称。", 38),
    ("填固定碳含量和挥发分含量，数据来源选“实测值”或“计算值”。基准空白按收到基，含量单位空白按 %。干基须填实际收到基水分和换算方法，质量及含量分别换算一次。", 39),
    ("B.6 烟气焚烧治理", 23),
    ("每行填一个实际排放源同一计量边界内的监测段。同一排放源和计量边界沿用各自编号，不同排放源使用不同编号，监测段编号须唯一。每行只填本段的数据。", 38),
    ("起止时间按整小时填文字，例如“2025-01-01 08:00”，结束时间不含终点。时长优先用 h 填整数小时；使用 d 时，须与起止时间换算的精确值一致。监测缺口不补零、不年化。", 40),
    ("B.7 烟气脱硫净化", 23),
    ("在 K、L 列分别选择含量、转化率来源；选实测时填写 D、F 列。单批仅有一种有效组分时才可用缺省含量；多组分逐项实测。每批整剂净耗量只计一次，组分含量按原值填报。", 41),
    ("J 列选择排放因子来源。匹配标准附录 C.2 时可采用缺省值，否则在 H 列填实测值。同一设施可使用相同设施编号，各批次分别填报。", 37),
    ("B.9 购入和输出热力", 23),
    ("支持饱和蒸汽、过热蒸汽。在 H 列选“已知焓”时，于 F 列填焓值。选择自动计算时，D 列填绝对压力，过热蒸汽另在 E 列填温度。自动计算仅适用于干饱和蒸汽和单相过热蒸汽。", 41),
    ("I 列选“缺省值”时将 G 列留空；选“实测值”须填 G 列，实测为零时填 0。L 列来源说明可选填。", 33),
    ("购入热力须填 J、K 列以确认热源边界和供热燃料是否已计入。边界内热源已计入燃料时，仅保留燃料排放；其他边界内、未知或矛盾情形须先核对。输出热力无需填 J、K 列。", 41),
)


def tag(name):
    return f"{{{SPREADSHEET_NS}}}{name}"


def worksheet_xml(guide_styles):
    root = ET.Element(tag("worksheet"))
    views = ET.SubElement(root, tag("sheetViews"))
    ET.SubElement(views, tag("sheetView"), workbookViewId="0", showGridLines="0", tabSelected="1")
    cols = ET.SubElement(root, tag("cols"))
    ET.SubElement(cols, tag("col"), min="1", max="1", width="108", customWidth="1")
    data = ET.SubElement(root, tag("sheetData"))
    for number, (text, height) in enumerate(GUIDE_ROWS, start=1):
        row = ET.SubElement(data, tag("row"), r=str(number), ht=str(height), customHeight="1")
        style = guide_styles["title" if number == 1 else "header" if height == 23 else "body"]
        cell = ET.SubElement(row, tag("c"), r=f"A{number}", t="inlineStr", s=style)
        ET.SubElement(ET.SubElement(cell, tag("is")), tag("t")).text = text
    ET.SubElement(root, tag("sheetProtection"), sheet="1")
    return ET.tostring(root, encoding="utf-8")


def revise_footers(data, number):
    sheet = ET.fromstring(data)
    view = sheet.find(f"{tag('sheetViews')}/{tag('sheetView')}")
    view.attrib.pop("tabSelected", None)
    rows = sheet.find(tag("sheetData"))
    keep, *remove = FOOTERS[number]
    for row in list(rows):
        index = int(row.get("r"))
        if index in remove:
            rows.remove(row)
        elif index == keep:
            cell = row.find(f"{tag('c')}[@r='A{keep}']")
            cell.find(f"{tag('is')}/{tag('t')}").text = "数据提示：本表填报方法见“填写说明”。"
            row.set("ht", "24")
            row.set("customHeight", "1")
    merges = sheet.find(tag("mergeCells"))
    if merges is not None:
        for merge in list(merges):
            if any(merge.get("ref").startswith(f"A{row}:") for row in remove):
                merges.remove(merge)
        merges.set("count", str(len(merges)))
    return ET.tostring(sheet, encoding="utf-8")


def generated_bytes():
    raw = SOURCE.read_bytes()
    if sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError("v11 母版校验失败。")
    ET.register_namespace("", SPREADSHEET_NS)
    ET.register_namespace("r", OFFICE_REL_NS)
    result = BytesIO()
    worksheets = {f"xl/worksheets/sheet{number}.xml": number for number in FOOTERS}
    with ZipFile(BytesIO(raw)) as source, ZipFile(result, "w") as output:
        supplement = ET.fromstring(source.read("xl/worksheets/sheet10.xml"))
        guide_styles = {
            name: supplement.find(f".//{tag('c')}[@r='{cell}']").get("s")
            for name, cell in (("title", "A1"), ("header", "A8"), ("body", "C4"))
        }
        for member in source.infolist():
            data = source.read(member.filename)
            if member.filename in worksheets:
                data = revise_footers(data, worksheets[member.filename])
            elif member.filename == "xl/workbook.xml":
                book = ET.fromstring(data)
                views = book.find(tag("bookViews"))
                views.find(tag("workbookView")).set("activeTab", "10")
                ET.SubElement(book.find(tag("sheets")), tag("sheet"), {
                    "name": "填写说明", "sheetId": "11", f"{{{OFFICE_REL_NS}}}id": GUIDE_REL_ID,
                })
                for name in book.find(tag("definedNames")):
                    sheet = int(name.get("localSheetId")) + 1
                    if sheet in (2, 3, 4, 5):
                        name.text = name.text.rsplit("$", 1)[0] + f"${FOOTERS[sheet][0]}"
                data = ET.tostring(book, encoding="utf-8")
            elif member.filename == "xl/_rels/workbook.xml.rels":
                relationship = f'<Relationship Id="{GUIDE_REL_ID}" Type="{OFFICE_REL_NS}/worksheet" Target="/{WORKSHEET_PATH}"/>'
                data = data.replace(b"</Relationships>", relationship.encode() + b"</Relationships>")
            elif member.filename == "[Content_Types].xml":
                entry = f'<Override PartName="/{WORKSHEET_PATH}" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                data = data.replace(b"</Types>", entry.encode() + b"</Types>")
            output.writestr(member, data)
        guide_file = ZipInfo(WORKSHEET_PATH, (2026, 12, 6, 0, 0, 0))
        guide_file.compress_type = ZIP_DEFLATED
        output.writestr(guide_file, worksheet_xml(guide_styles))
    return result.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    content = generated_bytes()
    if args.write:
        TARGET.write_bytes(content)
    elif TARGET.read_bytes() != content:
        raise ValueError("v12 投影与受控资源不一致。")
    print(sha256(content).hexdigest())
