"""GB/T 32151.11—2026 coal mines and methane recovery by mine and route."""
from calendar import isleap
from collections import Counter, defaultdict
from decimal import Decimal

from .industry_energy_annual import (
    SECTOR_CHECK, AUTHORITY, FLOW, NOTE, annual_calculation, choice, formula_table, methods,
    prepare_form, shared_tables, text_value,
)
from .industry_formula import Field

STANDARD_ID = "gbt_32151_11_2026"
ALGORITHM_VERSION = "COAL-2026-2"
_RULES = methods(STANDARD_ID)
MINE = ("mine_id", "所属煤矿", "")
COMBUSTION = ("发电", "供热", "火炬", "无焰氧化")
NONCOMBUSTION = ("提浓", "原料", "外售")
FORM_SPEC = {
    "title": "煤炭生产企业年度碳排放核算",
    "headers": (SECTOR_CHECK, ("noncontinuous_annual", "是否需要用非连续月均风排数据外推年度（是、否）", ""), *AUTHORITY),
    "tables": {
        **shared_tables(_RULES),
        "mines": ("煤矿开采和矿后活动", (
            MINE, ("kind","开采类型（井工、露天）",""), ("method","开采甲烷方法（连续实测、产量因子）",""),
            ("coal","年原煤产量","t"), ("ch4_factor","开采甲烷因子","Nm³ CH₄/t"),
            ("co2_outburst","井工矿是否二氧化碳突出（是、否）",""),
            ("co2_factor","二氧化碳相对涌出量","Nm³ CO₂/t"), ("post_activity","是否有矿后活动（有、无）",""),
            ("post_factor","矿后甲烷因子","Nm³ CH₄/t"), ("drainage_present","实测矿是否有抽采（是、否）",""), NOTE)),
        **{key:formula_table(_RULES[key], extra=(MINE,("meter","同一监测点名称（多时段时填）",""))) for key in ("ventilation", "extraction")},
        "treatment": ("瓦斯回收或销毁", (FLOW,MINE,("route","去向（发电、供热、提浓、原料、外售、火炬、无焰氧化）",""),
                       ("volume","瓦斯标况体积","万Nm³"), ("methane_pct","甲烷体积分数","%"),
                       ("oxidation_pct","燃烧途径碳氧化率","%"),("carbon","除二氧化碳外的含碳量","tC/万Nm³"),NOTE)),
    },
}


def prepare_enterprise(header, tables):
    return prepare_form(STANDARD_ID, FORM_SPEC, header, tables)


def _mines(book):
    mines = {}
    totals = {}
    measured = {}
    for _, row in book.entries("mines"):
        mine = text_value(row.get("mine_id"), "煤矿标识", required=True)
        if mine in mines:
            raise ValueError(f"煤矿“{mine}”重复登记。")
        kind = choice(row, "kind", "开采类型", ("井工", "露天"))
        how = choice(row, "method", "开采甲烷方法", ("产量因子", "连续实测"))
        coal = Field("coal", "年原煤产量", "t").parse(row.get("coal"))
        note = row.get("source_note", "")
        volumes = dict(underground=Decimal(0), surface=Decimal(0), postmining=Decimal(0))
        if how == "连续实测":
            if kind != "井工" or "ch4_factor" in row:
                raise ValueError("连续实测只用于井工矿，同一矿年不能再按开采甲烷因子计算。")
            measured[mine] = choice(row, "drainage_present", "是否抽采", ("是", "否")) == "是"
        else:
            if "drainage_present" in row:
                raise ValueError("按产量因子核算的煤矿请勿再填写抽采实测选项。")
            group = "underground" if kind == "井工" else "surface"
            volumes[group] = book.evaluate(group + "_factor", {"coal":coal, "factor":row.get("ch4_factor")}, mine, note)
        if kind == "井工":
            outburst = choice(row, "co2_outburst", "井工矿是否二氧化碳突出", ("是", "否"))
            if outburst == "是" or "co2_factor" in row:
                amount = book.evaluate("co2_fugitive", {"coal":coal,"relative_co2":row.get("co2_factor")}, mine, note)
                book.contribute("井工开采二氧化碳逸散", amount)
        elif "co2_outburst" in row or "co2_factor" in row:
            raise ValueError("式（14）的二氧化碳逸散仅适用于井工矿。")
        if choice(row, "post_activity", "是否有矿后活动", ("有","无")) == "有":
            volumes["postmining"] = book.evaluate("postmining_factor", {"coal":coal,"factor":row.get("post_factor")}, mine, note)
        elif "post_factor" in row:
            raise ValueError("已选择无矿后活动，请核对同时填写的矿后排放因子。")
        mines[mine] = volumes
    max_hours = 24*(365+isleap(book.payload["header"]["year"]))
    for key in ("ventilation","extraction"):
        row_counts = Counter(row.get("mine_id") for row in book.payload["tables"][key])
        hours_by_meter = defaultdict(Decimal)
        seen = set()
        for aid,row in book.entries(key,named=True):
            mine = row.get("mine_id")
            if mine not in measured or (key == "extraction" and not measured[mine]):
                raise ValueError("风排或抽采实测行需归入采用相应实测途径的井工矿。")
            meter = row.get("meter")
            if row_counts[mine] > 1 and meter is None:
                label = book.spec["tables"][key][0]
                raise ValueError(f"煤矿“{mine}”的{label}有多行，请为“{aid}”填写监测点名称。")
            meter_key = (mine, meter)
            hours_by_meter[meter_key] += Field("hours","时段长度","h").parse(row.get("hours"))
            if hours_by_meter[meter_key] > max_hours:
                raise ValueError("同一矿井监测点年度累计小时超过该公历年的总小时数。")
            seen.add(mine)
            mines[mine]["underground"] += book.evaluate(key,row,aid,row.get("source_note",""))
        expected = {mine for mine, drainage in measured.items() if key == "ventilation" or drainage}
        if seen != expected:
            raise ValueError("连续实测矿缺少已选风排或抽采途径的实测明细。")
    for mine, volumes in mines.items():
        total = sum(volumes.values(), Decimal(0))
        if total < 0:
            raise ValueError(f"煤矿“{mine}”的年度甲烷量为负，请核对进回风及时间边界。")
        amount = book.evaluate("methane_equivalent",{**volumes,"gwp":book.gwp},mine)
        book.contribute("开采及矿后甲烷逸散当量", amount, gas="CH4")
        totals[mine] = total
    return totals


def _sources(book):
    if choice(book.payload["header"],"noncontinuous_annual","是否以非连续风排外推年度",("是","否")) == "是":
        raise ValueError("非连续月均风排式（8）的年度时长口径待确定，当前不能形成该企业总量。")
    book.use_standard_gwp()
    gross = _mines(book)
    removed = defaultdict(Decimal)
    for aid,row in book.entries("treatment",named=True):
        mine = row.get("mine_id")
        if mine not in gross:
            raise ValueError("每一笔瓦斯处置均需关联已登记的煤矿。")
        route = choice(row,"route","瓦斯去向",(*COMBUSTION,*NONCOMBUSTION))
        used = route not in ("火炬","无焰氧化")
        note = row.get("source_note","")
        if route in NONCOMBUSTION:
            if "carbon" in row or ("oxidation_pct" in row and Field("oxidation_pct","氧化率","%").parse(row["oxidation_pct"]) != 100):
                raise ValueError("提浓、原料或外售按全量回收核算，请核对燃烧参数。")
            co2 = Decimal(0)
            oxidation = "100"
        else:
            co2 = book.evaluate("coal_gas_co2",row,aid,note)
            oxidation = row.get("oxidation_pct")
        ch4 = book.evaluate("methane_used" if used else "methane_destroyed", {**row,"oxidation_pct":oxidation},aid,note)
        removed[mine] += ch4
        if removed[mine] > gross[mine]:
            raise ValueError(f"煤矿“{mine}”的利用和销毁甲烷超过该矿已计入的甲烷量。")
        values = dict(used_co2=co2 if used else 0, destroyed_co2=0 if used else co2,
                      used_ch4=ch4 if used else 0, destroyed_ch4=0 if used else ch4, gwp=book.gwp)
        book.contribute("瓦斯利用及销毁净调整",book.evaluate("recovery_adjustment",values,aid),gas="CO2e")


def calculate_coal_enterprise(payload):
    return annual_calculation(payload, STANDARD_ID, FORM_SPEC, ALGORITHM_VERSION, _sources)
