"""GB/T 32151.16—2023 upstream oil/gas enterprise with linked recovery streams."""
from collections import defaultdict
from decimal import Decimal

from .industry_energy import CH4
from .industry_energy_annual import (
    SECTOR_CHECK, AUTHORITY, FLOW, NOTE, annual_calculation, choice, field_columns, formula_table,
    methods, prepare_form, shared_tables, text_value,
)

STANDARD_ID = "gbt_32151_16_2023"
ALGORITHM_VERSION = "UPSTREAM-2023-1"
_RULES = methods(STANDARD_ID)
_METHANE_SOURCES = {
    "well_test_ch4":"勘探开发试气放空",
    "extraction_vent":"油气开采工艺放空", "extraction_leak":"油气开采逸散",
    "processing_vent":"天然气处理工艺放空", "processing_leak":"天然气处理逸散",
    "pipeline_vent":"天然气长输储运工艺放空", "oil_pipeline_leak":"原油长输储运逸散",
    "gas_pipeline_leak":"天然气长输储运逸散",
}
_CO2_SOURCES = {
    "sweetening":"天然气净化脱硫脱碳", "sulfur_hydrogen":"硫磺回收制氢",
}
_RECOVERY = ("recovered_co2_gas", "recovered_co2_liquid")


def _flare_form(key):
    return ("正常火炬（每时段）" if key=="normal_flare" else "非正常火炬（每次事件）",
            (FLOW,*field_columns(_RULES[key+"_co2"]),("methane_pct","未燃甲烷计算用原气甲烷摩尔分数","%"),NOTE))


FORM_SPEC = {
    "title":"石油天然气生产企业年度碳排放核算",
    "headers":(SECTOR_CHECK,*AUTHORITY),
    "tables":{
        **shared_tables(_RULES),
        "normal_flare":_flare_form("normal_flare"), "abnormal_flare":_flare_form("abnormal_flare"),
        **{key:formula_table(_RULES[key],exclude=("gwp",)) for key in (*_METHANE_SOURCES,*_CO2_SOURCES,*_RECOVERY,"geologic_co2")},
        "recovered_ch4":formula_table(_RULES["recovered_ch4"],exclude=("gwp",),extra=(
            ("source_flow","产生这股甲烷的活动标识",""),("already_net","源项是否已扣回收量（是、否）",""),)),
    },
}


def prepare_enterprise(header, tables):
    return prepare_form(STANDARD_ID, FORM_SPEC, header, tables)


def _sources(book):
    book.use_standard_gwp()
    gross_equivalent = {}
    for key in ("normal_flare","abnormal_flare"):
        for activity,row in book.entries(key,named=True):
            note=row.get("source_note","")
            co2=book.evaluate(key+"_co2",row,activity,note)
            ch4=book.evaluate(key+"_ch4",row,activity,note)
            if Decimal(row["co2_pct"])+Decimal(row["methane_pct"])>100:
                raise ValueError("同一股火炬气中二氧化碳和甲烷摩尔分数之和不能超过 100%。")
            book.contribute("火炬二氧化碳",co2,trace=book.traces[-2])
            book.contribute("火炬未燃甲烷当量",ch4*book.gwp,gas="CH4")
            gross_equivalent[activity]=ch4*book.gwp
    for key,category in _METHANE_SOURCES.items():
        for activity,row in book.entries(key,named=True):
            quantity=book.evaluate(key, {**row,"gwp":book.gwp}, activity,row.get("source_note",""))
            if book.rules[key].unit==CH4:
                amount=quantity*book.gwp
            else:
                amount=quantity
            book.contribute(category,amount,gas="CH4")
            gross_equivalent[activity]=amount
    for key,category in _CO2_SOURCES.items():
        book.simple(key,category,named=True)
    recovered=defaultdict(Decimal)
    for activity,row in book.entries("recovered_ch4",named=True):
        origin=text_value(row.get("source_flow"),"甲烷来源活动标识",required=True)
        if origin not in gross_equivalent:
            raise ValueError("回收甲烷应关联同一边界中已经计算的原排放源。")
        if choice(row,"already_net","源项是否已扣回收量",("是","否"))=="是":
            raise ValueError("已在原排放源中扣除的甲烷不能再次扣除。")
        amount=book.evaluate("recovered_ch4",{**row,"gwp":book.gwp},activity,row.get("source_note",""))
        recovered[origin]+=amount
        if recovered[origin]>gross_equivalent[origin]:
            raise ValueError(f"归属“{origin}”的回收甲烷超过该源已计入的甲烷量。")
        book.contribute("甲烷回收利用扣减",-amount,gas="CH4")
    for key in _RECOVERY:
        book.simple(key,"二氧化碳回收利用扣减",sign=-1,named=True)
    book.simple("geologic_co2","本企业二氧化碳地质封存扣减",sign=-1,named=True)


def calculate_upstream_enterprise(payload):
    return annual_calculation(payload, STANDARD_ID, FORM_SPEC, ALGORITHM_VERSION, _sources)
