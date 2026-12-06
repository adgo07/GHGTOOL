"""Annual energy-sector ledgers: common flat input and signed source projection.

Sector modules define allowed tables, routes and their original clauses. The
calculator only aggregates entries produced by those explicitly selected methods.
"""
from collections import defaultdict
from collections.abc import Mapping
from decimal import Context, Decimal, DecimalException, localcontext
from importlib.resources import files
import json
import re

from .industry_output_identity import line_key
from .industry_energy import CO2, CO2E, FORMULAS, MOLAR_VOLUME
from .industry_formula import Field, POLICY
from .industry_input_values import ACTIVITY_PROOF_WARNING, SCOPE_CONFIRMATION_REQUIRED
from .carbon_material import SteamKind
from .industry_thermal import steam_heat_with_state, thermal_quantities

COMMON_HEADERS = {"year", "enterprise_name", "scope_confirmed"}
FLOW = ("flow_id", "本笔物流或活动标识", "")
NOTE = ("source_note", "来源说明（选填）", "")
UNIT = ("unit_id", "核算单元（单一单元可留空）", "")
DIRECTION = ("direction", "物流方向（投入、产品、其他输出）", "")
LINK = ("transfer_id", "跨单元调拨标识（外部流留空）", "")
AUTHORITY = (("authority_gwp", "主管部门另行规定的甲烷全球变暖潜势（适用时填）", "tCO₂e/tCH₄"),
             ("authority_rule", "另行规定的名称（适用时填）", ""))
SECTOR_CHECK = ("other_sector_sources", "另有本标准未涵盖的行业排放活动时填“有”", "")
FUEL = ("fuel_mass", "fuel_gas", "fuel_energy")
UTILITIES = ("power_in", "heat_in", "power_out", "heat_out")
THERMAL_CLAUSE = {
    "gbt_32151_10_2023": "6.2.5.2 式（18）、（19）", "gbt_32151_11_2026": "6.2.6 式（26）、（27）",
    "gbt_32151_15_2023": "6.2.6 式（25）、（26）", "gbt_32151_16_2023": "6.2.14 式（32）、（33）",
}
PARAMETER_FIELDS = {
    "factor", "carbon_intensity", "carbon", "carbon_pct", "oxidation_pct", "co2_pct", "co_pct",
    "methane_pct", "carbon_atoms", "before_pct", "after_pct", "raw_carbon_pct", "product_carbon_pct",
    "feed_pct", "eo_pct", "eg_pct", "purity_pct", "conversion_pct", "formation", "removal_pct", "use_pct",
    "return_pct", "inlet_pct", "in_pct", "out_pct", "relative_co2", "injected_pct", "purchased_pct",
    "ch4_factor","post_factor","co2_factor",
}


def number_text(value):
    return format(value, "f")


def text_value(value, label, *, required=False):
    if value is None:
        value = ""
    if not isinstance(value, str) or (required and not value.strip()):
        raise ValueError(f"请填写{label}。")
    return value.strip()


def choice(row, key, label, choices):
    value = text_value(row.get(key), label, required=True)
    if value not in choices:
        raise ValueError(f"{label}请填写{'、'.join(choices)}中的一项。")
    return value


def methods(standard):
    return {item.key: item for item in FORMULAS[standard]}


def field_columns(formula, *, exclude=()):
    return tuple((f.key, f.label, f.unit) for f in formula.fields if f.key not in exclude)


def formula_table(formula, *, extra=(), exclude=()):
    return formula.title, (FLOW, *extra, *field_columns(formula, exclude=exclude), NOTE)


def shared_tables(rules):
    result = {key: formula_table(rules[key]) for key in (*FUEL, *UTILITIES)}
    for key, label, unit in (("fuel_ncv_solid","固液燃料","t"),("fuel_ncv_gas","气体燃料","万Nm³")):
        result[key] = (label+"按实物量和低位发热量", (
            FLOW, ("amount","该燃料消耗量",unit), ("ncv","低位发热量","GJ/"+unit),
            *field_columns(rules["fuel_energy"],exclude=("energy",)),NOTE))
    result["fuel_gas_composition"] = ("按实测组分的气体燃料", (
        FLOW, ("volume","标况燃料体积","万Nm³"), ("oxidation_pct","碳氧化率","%"), NOTE))
    result["fuel_gas_components"] = ("实测气体的各含碳组分（其余须为无碳组分）", (
        FLOW, ("component","组分名称",""), ("carbon_atoms","每分子碳原子数",""),
        ("fraction_pct","该组分的摩尔或体积分数","%"), NOTE))
    result["water_steam"] = ("购入或输出热水、蒸汽（按吨换算）", (
        FLOW, ("direction","方向（购入、输出）",""), ("state","热水、已知焓、干饱和蒸汽或过热蒸汽",""),
        ("quantity","工质质量","t"), ("temperature","温度（按方法填写）","℃"),
        ("pressure","绝对压力（按方法填写）","MPa"), ("enthalpy","已知比焓（按方法填写）","kJ/kg"),
        ("factor","该方向热力排放因子","tCO₂/GJ"), NOTE))
    if "co2_fugitive" in rules:
        result["nonfossil_power"] = ("外购非化石电力（与常规购电分开填）", (
            FLOW, ("route","途径（未并网直供、市场交易计零、市场交易单列）",""),
            ("amount","该途径电量","MWh"), ("factor","需求方规定的单列因子（适用时填）","tCO₂/MWh"),
            ("inclusion","单列结果按需求方要求（并入总量、仅单列）",""), NOTE))
    else:
        result["green_power"] = ("绿电使用情况（外购量已含在购入电量内）", (
            FLOW, ("kind","来源（外购、自产自用）",""), ("amount","绿色电力","MWh"), NOTE))
    return result


def material_tables():
    return {key: (title,(FLOW, UNIT, DIRECTION, ("amount","原始数量",unit),
                        ("carbon","原料或输出物含碳量",carbon_unit), LINK, NOTE))
            for key,title,unit,carbon_unit in (
                ("feed_solid","原料及输出物的固液碳流","t","tC/t"),
                ("feed_gas","原料及输出物的气体碳流","万Nm³","tC/万Nm³"))}


def _keys(value, names, label):
    if not isinstance(value, Mapping) or set(value) - set(names):
        raise ValueError(f"{label}的格式、列名或所选方法不匹配。")


def prepare_form(standard, spec, header, tables):
    _keys(header, COMMON_HEADERS | {key for key, _, _ in spec["headers"]}, "年度信息")
    _keys(tables, spec["tables"], "业务明细")
    if header.get("scope_confirmed") is not True:
        raise ValueError(SCOPE_CONFIRMATION_REQUIRED)
    if header.get("other_sector_sources") not in (None,"","无","有"):
        raise ValueError("其他行业排放活动请填有或无。")
    if header.get("other_sector_sources") == "有":
        raise ValueError("本标准未涵盖的行业活动需按相应标准分别核算，当前不能形成完整企业总量。")
    year = str(header.get("year", "")).strip()
    if not re.fullmatch(r"[1-9][0-9]{3}", year):
        raise ValueError("请填写四位公历核算年度。")
    h = {"year":int(year),"scope_confirmed":True,"enterprise_name":text_value(header.get("enterprise_name"),"企业名称")}
    for key, label, _ in spec["headers"]:
        val = header.get(key)
        if val is not None and val != "":
            if isinstance(val,(int,Decimal)) and not isinstance(val,bool):
                val = str(val)
            h[key] = text_value(val,label)
    clean = {}
    for table,(label,columns) in spec["tables"].items():
        source=tables.get(table,[])
        if not isinstance(source,list):
            raise ValueError(f"{label}须按行填写。")
        names={key for key, _, _ in columns}
        clean_rows=[]
        for raw in source:
            _keys(raw,names,label)
            row={}
            for key,value in raw.items():
                if value is None or value == "":
                    continue
                if isinstance(value,bool) or not isinstance(value,(str,int,Decimal)):
                    raise ValueError(f"{label}请使用十进制数或文字。")
                value=str(value).strip()
                if value:
                    row[key]=value
            if row:
                clean_rows.append(row)
        clean[table]=clean_rows
    return {"standard_id":standard,"header":h,"tables":clean}


class AnnualLedger:
    def __init__(self, payload, spec, version):
        self.standard=payload["standard_id"]
        self.version=version
        self.spec=spec
        self.payload=payload
        self.rules=methods(self.standard)
        self.amounts={}
        self.lines=[]
        self.traces=[]
        self.parameters=[]
        self.warnings=[]
        self.activities=set()
        self._parameter_keys=set()
        self.active_unit=None
        self.unit_amounts=defaultdict(Decimal)
        self._source_note_missing=False
        self.gwp=None

    def use_standard_gwp(self):
        asset=json.loads(files("packages.standards").joinpath("energy_gwp_parameters.json").read_text(encoding="utf8"))
        row={**asset[self.standard],"version":asset["asset_version"],"source_id":self.standard,
             "selection_method":"STANDARD_REQUIRED" if self.standard=="gbt_32151_10_2023" else "SYSTEM_RECOMMENDED"}
        h=self.payload["header"]
        if h.get("authority_gwp") or h.get("authority_rule"):
            if not h.get("authority_rule"):
                raise ValueError("另行采用的甲烷表征因子需明确对应的主管部门规定。")
            value=Field("authority_gwp","另行规定的甲烷全球变暖潜势","tCO₂e/tCH₄",exclusive_minimum=True).parse(h.get("authority_gwp"))
            row.pop("source_id")
            row.update(value=number_text(value),source=h["authority_rule"],version="",location="",selection_method="MANUAL_OVERRIDE")
        self.parameters.append(row)
        self.gwp=POLICY.parse(row["value"])

    def entries(self, table, *, named=False):
        """Assign one unique physical activity to one route before splitting its gases."""
        for i,row in enumerate(self.payload["tables"].get(table,[]),1):
            aid=text_value(row.get("flow_id"),f"{self.spec['tables'][table][0]}第{i}行的物流或活动标识",required=named)
            aid=aid or f"{self.spec['tables'][table][0]}第{i}行"
            if aid in self.activities:
                raise ValueError(f"物流或活动“{aid}”重复，请把同一份数量归入一个途径。")
            self.activities.add(aid)
            try:
                self.active_unit=row.get("unit_id","企业")
                yield aid,row
            finally:
                self.active_unit=None

    def parameter(self, activity, key, label, value, unit, note, clause):
        signature=(activity,key,value,unit,note)
        if signature in self._parameter_keys:
            return
        self._parameter_keys.add(signature)
        self.parameters.append(dict(key=f"p{len(self.parameters)+1}.{key}",label=f"{activity} · {label}",
                                    value=number_text(value),unit=unit,source=note,version="",location="",
                                    formula_clause=clause))
        if not note:
            self._source_note_missing=True

    def evaluate(self,key,values,activity,note=""):
        rule=self.rules[key]
        parsed={f.key:f.parse(values.get(f.key)) for f in rule.fields}
        result=rule.calculate(parsed)
        for f in rule.fields:
            if f.key in PARAMETER_FIELDS:
                self.parameter(activity,f.key,f.label,parsed[f.key],f.unit,note,rule.clause)
        self.traces.append(dict(activity=activity,method=key,clause=rule.clause,physical_amount=number_text(result),unit=rule.unit))
        return result

    def contribute(self,category,value, *, unit=None, gas="CO2", trace=None, source=None):
        # Each signed term retains the row and formula that produced the amount.
        trace = self.traces[-1] if trace is None else trace
        source = source or trace['method']
        # Parts 10 and 16 express the individual terms of equation (1) as equivalents,
        # including terms whose underlying physical gas is solely CO₂.
        equivalent = gas != 'CO2' or self.standard in ('gbt_32151_10_2023', 'gbt_32151_16_2023')
        self.lines.append(dict(source_key=source, line_key=line_key(source, trace['activity']),
                               gas_id=gas, label=f"{category} · {trace['activity']}", method=trace['method'],
                               activity_id=trace['activity'], clause=trace['clause'], amount=number_text(value),
                               unit=CO2E if equivalent else CO2))
        if self.standard == "gbt_32151_10_2023":
            self.unit_amounts[unit or self.active_unit or "企业"] += value
        self.amounts[category]=self.amounts.get(category,Decimal(0))+value

    def simple(self,key,category,*,sign=1,named=False):
        for aid,row in self.entries(key,named=named):
            self.contribute(category,sign*self.evaluate(key,row,aid,row.get("source_note","")))

    def shared_energy(self):
        for key in FUEL:
            self.simple(key,"化石燃料燃烧",named=True)
        self.measured_fuels()
        categories={"power_in":"购入电力","power_out":"输出电力扣减","heat_in":"购入热力","heat_out":"输出热力扣减"}
        for key in UTILITIES:
            self.simple(key,categories[key],sign=-1 if key.endswith("_out") else 1)
        self.electricity_boundary()
        heat_rules={f.key:f for f in thermal_quantities(THERMAL_CLAUSE[self.standard])}
        aliases={"热水":"hot_water","已知焓":"steam_known","干饱和蒸汽":"steam_saturated","过热蒸汽":"steam_superheated"}
        for aid,row in self.entries("water_steam",named=True):
            how=choice(row,"state","工质或换算方法",tuple(aliases))
            direction=choice(row,"direction","热力方向",("购入","输出"))
            method=heat_rules[aliases[how]]
            fields={f.key for f in method.fields}
            if ({"quantity","temperature","pressure","enthalpy"} & row.keys())-fields:
                raise ValueError("同一热力记录只能填写一种换算方法用到的状态数据。")
            parsed = {f.key:f.parse(row.get(f.key)) for f in method.fields}
            if method.key in ("steam_saturated","steam_superheated"):
                kind = SteamKind.SATURATED if method.key == "steam_saturated" else SteamKind.SUPERHEATED
                amount, steam = steam_heat_with_state(parsed,kind)
                self.parameter(aid,"enthalpy","IF97 蒸汽比焓",steam.enthalpy_kj_per_kg,"kJ/kg",
                               steam.implementation,method.clause)
                self.parameters[-1].update(selection_method="DERIVED",version=steam.implementation_version,
                                           location=steam.method_version,revision=steam.implementation_revision,
                                           property_profile=steam.numeric_profile_id,phase=steam.actual_phase,
                                           pressure_mpa=number_text(steam.pressure_mpa),
                                           temperature_c=None if steam.temperature_c is None else number_text(steam.temperature_c))
            else:
                amount = method.calculate(parsed)
                for f in method.fields:
                    if f.key in ("enthalpy","temperature"):
                        self.parameter(aid,f.key,f.label,parsed[f.key],f.unit,row.get("source_note",""),method.clause)
            self.traces.append(dict(activity=aid,method=method.key,clause=method.clause,physical_amount=number_text(amount),unit="GJ"))
            key="heat_in" if direction=="购入" else "heat_out"
            result=self.evaluate(key,{"amount":amount,"factor":row.get("factor")},aid,row.get("source_note",""))
            self.contribute(categories[key],result if direction=="购入" else -result)

    def electricity_boundary(self):
        if "green_power" in self.spec["tables"]:
            purchased = sum((Decimal(r["amount"]) for r in self.payload["tables"]["power_in"]),Decimal(0))
            green_purchased = Decimal(0)
            for aid,row in self.entries("green_power"):
                kind = choice(row,"kind","绿色电力来源",("外购","自产自用"))
                quantity = Field("amount","绿电量","MWh").parse(row.get("amount"))
                if kind == "外购":
                    green_purchased += quantity
                self.traces.append(dict(activity=aid,method="green_power",clause="4.1",physical_amount=number_text(quantity),unit="MWh",source=kind))
            if green_purchased > purchased:
                raise ValueError("外购绿电量超过已计入的购入电量，请先将外购绿电纳入购电总量。")
            return
        for aid,row in self.entries("nonfossil_power",named=True):
            route = choice(row,"route","外购非化石电力途径",("未并网直供","市场交易计零","市场交易单列"))
            included = True
            if route == "市场交易单列":
                factor = row.get("factor")
                included = choice(row,"inclusion","需求方规定的单列结果处理",("并入总量","仅单列")) == "并入总量"
            else:
                if "inclusion" in row or ("factor" in row and Field("factor","电力因子","tCO₂/MWh").parse(row["factor"]) != 0):
                    raise ValueError("选定的直供或市场计零途径按附录D取零，请核对另填的因子和单列规则。")
                factor = "0"
            source = row.get("source_note","") if route == "市场交易单列" else "GB/T 32151.11—2026 附录D.1"
            value = self.evaluate("power_in",{**row,"factor":factor},aid,source)
            self.traces[-1].update(clause="6.2.6 及附录D.1",route=route,included=included,
                                   purchased_mwh=number_text(Decimal(row["amount"])))
            if route != "市场交易单列":
                self.parameters[-1].update(selection_method="STANDARD_REQUIRED",source_id=self.standard,
                                           location="规范性附录D.1",version="2026")
            if included:
                self.contribute("外购非化石电力",value,source="nonfossil_power")

    def measured_fuels(self):
        clause = "6.2.2 式（4）"
        for table,unit in (("fuel_ncv_solid","t"),("fuel_ncv_gas","万Nm³")):
            for aid,row in self.entries(table,named=True):
                amount = Field("amount","燃料消耗量",unit).parse(row.get("amount"))
                ncv = Field("ncv","低位发热量","GJ/"+unit).parse(row.get("ncv"))
                note = row.get("source_note","")
                self.parameter(aid,"ncv","低位发热量",ncv,"GJ/"+unit,note,clause)
                energy = amount*ncv
                self.traces.append(dict(activity=aid,method=table,clause=clause,physical_amount=number_text(energy),unit="GJ"))
                self.contribute("化石燃料燃烧",self.evaluate("fuel_energy",{**row,"energy":energy},aid,note))
        composition = defaultdict(dict)
        clause = "6.2.2 式（3）"
        for row in self.payload["tables"]["fuel_gas_components"]:
            aid = text_value(row.get("flow_id"),"对应燃料物流标识",required=True)
            name = text_value(row.get("component"),"组分名称",required=True)
            if name in composition[aid]:
                raise ValueError(f"气体“{aid}”的组分“{name}”重复。")
            atoms = Field("carbon_atoms","分子碳原子数","").parse(row.get("carbon_atoms"))
            if atoms != atoms.to_integral_value():
                raise ValueError("每个分子的碳原子个数应为整数。")
            fraction = Field("fraction_pct","组分含量","%",maximum="100").parse(row.get("fraction_pct"))
            composition[aid][name] = (atoms,fraction)
            self.parameter(f"{aid} · {name}","fraction_pct","体积分数",fraction,"%",row.get("source_note",""),clause)
            self.parameter(f"{aid} · {name}","carbon_atoms","每分子碳原子数",atoms,"",row.get("source_note",""),clause)
        for aid,row in self.entries("fuel_gas_composition",named=True):
            components = composition.pop(aid,{})
            if not components or sum(frac for _,frac in components.values()) > 100:
                raise ValueError("燃料组分缺失或各组分百分数合计超过 100%。")
            carbon = sum(atoms*frac for atoms,frac in components.values())*12*10/(100*MOLAR_VOLUME)
            self.traces.append(dict(activity=aid,method="fuel_gas_components",clause=clause,
                                    physical_amount=number_text(carbon),unit="tC/万Nm³"))
            self.contribute("化石燃料燃烧",self.evaluate("fuel_gas",{**row,"carbon":carbon},aid,row.get("source_note","")))
        if composition:
            raise ValueError("气体组分明细缺少对应的燃料物流。")

    def materials(self):
        units=defaultdict(lambda:defaultdict(Decimal))
        links=defaultdict(list)
        for table in ("feed_solid","feed_gas"):
            for aid,row in self.entries(table,named=True):
                role=choice(row,"direction","碳流方向",("投入","产品","其他输出","单元内自用"))
                unit=row.get("unit_id","企业")
                quantity=Field("amount","原始数量","t" if table=="feed_solid" else "万Nm³").parse(row.get("amount"))
                factor_unit="tC/t" if table=="feed_solid" else "tC/万Nm³"
                carbon=Field("carbon","含碳量",factor_unit,maximum="1" if table=="feed_solid" else None).parse(row.get("carbon"))
                self.parameter(aid,"carbon","含碳量",carbon,factor_unit,row.get("source_note",""),self.rules["feed_carbon"].clause)
                if role=="单元内自用":
                    if row.get("transfer_id"):
                        raise ValueError("单元内自用流不能同时登记为跨单元调拨。")
                    continue
                raw=quantity*carbon
                units[unit][role]+=raw
                if row.get("transfer_id"):
                    links[row["transfer_id"]].append((unit,role,raw))
        for link,pair in links.items():
            if (len(pair)!=2 or pair[0][0]==pair[1][0] or
                sum(role=="投入" for _,role,_ in pair)!=1 or pair[0][2]!=pair[1][2]):
                raise ValueError(f"跨单元调拨“{link}”应有相同碳量、不同单元的一进一出。")
        for unit,rows in units.items():
            if "投入" not in rows:
                raise ValueError(f"{unit}的碳平衡缺原料投入明细。")
            amount=self.evaluate("feed_carbon",dict(feed_carbon=rows["投入"],product_carbon=rows["产品"],other_carbon=rows["其他输出"]),unit)
            if amount<0:
                self.warnings.append(f"{unit}的输出碳超过投入碳，请核对期间和计量边界。")
            self.contribute("原料碳平衡",amount,unit=unit)

    def finish(self):
        h=self.payload["header"]
        effective = {"gbt_32151_11_2026":"2026-10-01"}.get(self.standard,"2024-07-01")
        if h["year"] <= int(effective[:4]):
            self.warnings.append(f"该版本自 {effective} 实施，请核对所选年度的适用依据。")
        if self._source_note_missing:
            self.warnings.append(ACTIVITY_PROOF_WARNING)
        total_unit = CO2 if self.standard == 'gbt_32151_15_2023' else CO2E
        return dict(standard_id=self.standard,standard_version=self.standard.rsplit("_",1)[-1],
                    algorithm_version=self.version,numeric_profile="GHGTOOL_CARBON_DECIMAL40_CURRENT",
                    year=h["year"],enterprise_name=h["enterprise_name"],input_snapshot=self.payload,
                    parameter_snapshots=self.parameters,lines=self.lines,trace=self.traces, total_unit=total_unit,
                    unit_totals={k:number_text(v) for k,v in self.unit_amounts.items()},
                    rule_ids=list(dict.fromkeys(row["clause"] for row in self.traces)),
                    total_tco2e=number_text(sum(self.amounts.values(),Decimal(0))),warnings=self.warnings)


def annual_calculation(payload,standard,spec,version,sector):
    _keys(payload,("standard_id","header","tables"),"企业输入")
    if payload.get("standard_id")!=standard:
        raise ValueError("该企业输入不属于所选行业。")
    canonical=prepare_form(standard,spec,payload.get("header"),payload.get("tables"))
    ledger=AnnualLedger(canonical,spec,version)
    try:
        with localcontext(Context(prec=POLICY.precision,rounding=POLICY.rounding)):
            ledger.shared_energy()
            sector(ledger)
            return ledger.finish()
    except DecimalException as exc:
        raise ValueError("年度核算数值超出范围，请核对数量与单位。") from exc
