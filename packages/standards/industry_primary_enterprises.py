"""Annual GB/T 32151.21, .22, .23 and .25 balances from boundary-confirmed activities."""
from collections.abc import Mapping
from functools import lru_cache
from importlib.resources import files
import json
from .industry_output_identity import line_key
from decimal import Context, Decimal, localcontext
import unicodedata

from packages.standards.industry_enterprise_inputs import DISCLOSURES, validate_disclosures, blank, choice_list, evaluate_activity, year_number, yes_no
from packages.standards.industry_input_values import SCOPE_CONFIRMATION_REQUIRED
from packages.standards.industry_formula import POLICY, Field, Formula
from packages.standards.industry_regional import FORMULAS


ENTERPRISE_NAMES = {21: "铸造企业", 22: "畜禽养殖企业", 23: "种植业机构", 25: "食品、烟草及酒、饮料和精制茶企业"}
ENERGY_LABELS = {"purchased_power": "购入电力", "purchased_heat": "购入热力", "exported_power": "输出电力", "exported_heat": "输出热力"}
SPECIAL_LABELS = {
    21: {"metal_input": "熔炼含碳原料", "pouring_auxiliary": "浇注含碳辅料", "retained_castings": "铸件固碳"},
    22: {"enteric": "肠道甲烷", "manure_ch4": "粪便甲烷", "manure_n2o": "粪便氧化亚氮",
         "biogas_self": "沼气自用", "biogas_supplied": "沼气外供"},
    23: {"rice": "稻田甲烷", "fertilizer": "农田施肥"},
    25: {"carbonates": "碳酸盐使用", "co2_feedstock": "二氧化碳原料", "wastewater": "厌氧废水处理"},
}
DEDUCTION_SOURCES = frozenset(("exported_power", "exported_heat", "retained_castings", "biogas_self", "biogas_supplied"))
CH4_SOURCES = frozenset(("rice", "enteric", "manure_ch4", "biogas_self", "biogas_supplied", "wastewater"))
N2O_SOURCES = frozenset(("fertilizer", "manure_n2o"))
PARAMETERS = frozenset(("factor", "gwp", "lhv", "fossil_pct", "carbon_pct", "purity", "loss", "enthalpy",
                        "temperature", "pressure", "nitrogen_pct", "harvest_index", "return_pct", "root_shoot",
                        "direct", "indirect", "methane_pct", "direct_factor", "volatile_pct", "volatile_factor",
                        "leached_pct", "leached_factor", "capacity", "correction", "inlet", "outlet"))


@lru_cache(maxsize=1)
def _gwp_profiles():
    asset = json.loads(files("packages.standards").joinpath("regional_gwp_parameters.json").read_text(encoding="utf-8"))
    by_source = {}
    for standard, meta in asset["standards"].items():
        for p in meta["parameters"]:
            for source in p["sources"]:
                identity = standard, source
                if (identity in by_source or p["status"] not in ("DEFAULT", "REQUIRED")
                        or POLICY.parse(p["value"]) <= 0 or not p["location"] or not meta["official_url"]):
                    raise ValueError("行业 GWP 资产的来源、状态或数值无效。")
                by_source[identity] = dict(p, source_id=meta["source_id"], version=meta["version"],
                                           official_url=meta["official_url"], asset_version=asset["asset_version"])
    return by_source


def _gwp_selection(standard, source, values):
    rule = _gwp_profiles().get((standard, source))
    if rule is None:
        return values, None
    raw = values.get("gwp")
    declared = Decimal(rule["value"])
    provided = None if blank(raw) else Field("gwp", "全球变暖潜势", rule["unit"], exclusive_minimum=True).parse(raw)
    if rule["status"] == "REQUIRED" and provided is not None and provided != declared:
        raise ValueError(f"本项全球变暖潜势按标准取 {declared}。")
    manual = provided is not None and rule["status"] == "DEFAULT"
    value = provided if manual else declared
    snap = dict(key="gwp", label="采用的全球变暖潜势", unit=rule["unit"], value=str(value),
                gas_id=rule["gas_id"], selection_method="MANUAL_OVERRIDE" if manual else
                "STANDARD_REQUIRED" if rule["status"] == "REQUIRED" else "SYSTEM_RECOMMENDED")
    if not manual:
        for key in ("source_id", "version", "official_url", "location", "asset_version"):
            snap[key] = rule[key]
    return dict(values, gwp=value), snap


def _named(formula, key, title=None):
    return Formula(key, title or formula.title, formula.clause, formula.fields, formula.unit, formula.evaluate)


def _chain(first, second, key, title, intermediate):
    """Evaluate both published operations in one numeric context, with one field set."""
    extra = tuple(f for f in second.fields if f.key != intermediate)
    def evaluate(values):
        calculated = first.evaluate(values)
        return second.evaluate(values | {intermediate: calculated})
    return Formula(key, title, first.clause + "、" + second.clause, first.fields + extra, second.unit, evaluate)


def _common_sources(ref, part):
    fuel = ref["fuel_energy"]
    mass = _chain(ref["solid_liquid_fuel_energy"], fuel, "measured_mass", "固液化石燃料", "energy")
    gas = _chain(ref["gaseous_fuel_energy"], fuel, "measured_gas", "气体化石燃料", "energy")
    sources = {"fuel": (mass, gas, _named(fuel, "fuel_energy", "已核算的化石燃料热量"))}
    for s in ENERGY_LABELS:
        emission = ref[s]
        methods = [_named(emission, "metered", ENERGY_LABELS[s] + " · 计量值")]
        if part == 25 and s.endswith("heat"):
            methods += [_chain(ref[k], emission, k, ref[k].title, "energy")
                        for k in ("hot_water", "steam_known", "steam_saturated", "steam_superheated")]
        sources[s] = tuple(methods)
    return sources


def _foundry(ref):
    return {
        "metal_input": (ref["casting_raw"],),
        "pouring_auxiliary": (ref["casting_auxiliary"],
                              _chain(ref["casting_auxiliary_use"], ref["casting_auxiliary"], "inventory", "辅料购销存", "mass")),
        "retained_castings": (ref["casting_retained"],
                              _chain(ref["casting_output"], ref["casting_retained"], "inventory", "铸件产量购销存", "production"),
                              _chain(ref["casting_product_factor"], ref["casting_retained"], "carbon_test", "实测铸件含碳量", "factor")),
    }


def _livestock(ref):
    methods = {}
    for s in ("enteric", "manure_ch4", "manure_n2o"):
        methods[s] = (_named(ref[s], "annual_stock", "已知年平均存栏"),
                      _chain(ref["short_stock"], ref[s], "short_cycle", "不足一年 · 按饲养天数折算", "stock"))
    methods["enteric"] += (_chain(ref["enteric_factor"], ref["enteric"], "ruminant_energy",
                                  "反刍动物 · 按日摄取总能", "factor"),)
    feed_factor = _chain(ref["feed_energy"], ref["enteric_factor"], "feed_factor", "按干物质摄取量求肠道因子", "gross_energy")
    methods["enteric"] += (_chain(feed_factor, ref["enteric"], "ruminant_feed", "反刍动物 · 按日干物质采食量", "factor"),)
    for s in ("biogas_self", "biogas_supplied"):
        methods[s] = (_named(ref[s], "recovered"),)
    return methods


def _crops(ref):
    extras = (
        Field("direct_factor", "施氮直接转化因子", "tN₂O-N/tN"),
        Field("volatile_pct", "该肥种氮挥发比例", "%", maximum="100"),
        Field("volatile_factor", "挥发沉降转化因子", "tN₂O-N/tN"),
        Field("leached_pct", "氮淋溶径流比例", "%", maximum="100"),
        Field("leached_factor", "淋溶径流转化因子", "tN₂O-N/tN"),
        Field("gwp", "氧化亚氮全球变暖潜势", "tCO₂e/tN₂O", exclusive_minimum=True),
    )
    def field_method(nitrogen, key):
        def calculate(v):
            n = nitrogen.evaluate(v)
            direct = ref["field_n2o_direct"].evaluate({"nitrogen": n, "factor": v["direct_factor"]})
            dry = ref["field_n2o_volatilization"].evaluate({"nitrogen": n, "loss": v["volatile_pct"], "factor": v["volatile_factor"]})
            wet = ref["field_n2o_leaching"].evaluate({"nitrogen": n, "loss": v["leached_pct"], "factor": v["leached_factor"]})
            return ref["field_n2o_equivalent"].evaluate({"direct": direct, "volatilization": dry, "leaching": wet, "gwp": v["gwp"]})
        return Formula(key, nitrogen.title + " · 直接及两条间接排放", nitrogen.clause + "、式（6）～（9）",
                       nitrogen.fields + extras, "tCO₂e", calculate)
    return {"rice": (ref["rice_ch4"],),
            "fertilizer": tuple(field_method(ref[op], key) for op, key in (
                ("mineral_n", "mineral"), ("organic_n", "organic"), ("residue_n", "residue")))}


def _food(ref):
    consumed = Field("consumed", "该来源用作生产原料的二氧化碳量", "tCO₂")
    water = ref["wastewater_ch4"]
    # Raw water data, sludge and recovered methane retain three distinct units.
    water_fields = (ref["cod_removed"].fields + (water.fields[1],) + ref["wastewater_factor"].fields
                    + (water.fields[3], water.fields[4]))
    def water_balance(v):
        return water.evaluate(v | {"cod": ref["cod_removed"].evaluate(v), "factor": ref["wastewater_factor"].evaluate(v)})
    return {
        "carbonates": (ref["carbonates"],),
        "co2_feedstock": (_named(ref["industrial_co2_loss"], "industrial"),
                          Formula("fermentation", "发酵法原料 CO₂ · 排除", "5.2.3.1", (consumed,), "tCO₂", lambda _: Decimal(0)),
                          Formula("air_separation", "空气分离法原料 CO₂ · 排除", "5.2.3.1", (consumed,), "tCO₂", lambda _: Decimal(0))),
        "wastewater": (_named(water, "measured_cod", "已知总去除 COD 和甲烷因子"),
                       Formula("water_balance", "水量和进出水浓度法", "5.2.4 式（6）～（9）", water_fields, "tCO₂e", water_balance)),
    }


SECTOR_METHODS = {21: _foundry, 22: _livestock, 23: _crops, 25: _food}


def _freeze(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Mapping):
        return {k: _freeze(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_freeze(v) for v in value]
    return value


class AnnualEnterprise:
    """One standard's equation, methods, mandatory boundary decisions and disclosures."""

    def __init__(self, part):
        self.part = part
        self.standard_id = f"gbt_32151_{part}_2024"
        self.sources = {"fuel": "化石燃料燃烧", **SPECIAL_LABELS[part], **ENERGY_LABELS}
        ref = {f.key: f for f in FORMULAS[self.standard_id]}
        self.methods = _common_sources(ref, part) | SECTOR_METHODS[part](ref)
        self.separate_kinds = ("green_power", "ccus", "outsourcing") if part in (21, 22) else ("green_power",)
        self.condition_labels = {"has_other_standard_emissions": "边界内有需要按其他行业标准核算的排放"}
        if part == 22:
            self.condition_labels["has_biogas_flare"] = "本期边界内有沼气火炬燃烧"
        if part == 23:
            self.condition_labels["contracted_operations_reviewed"] = "已核对并纳入边界内外包或租赁作业的燃料、电热（含本期无此项）"
        headers = [(k, v, "是/否") for k, v in self.condition_labels.items()]
        headers.append(("absent_sources", "已确认不涉及的排放源（" + "、".join(self.sources.values()) + "；全部涉及填“无”）", "顿号分隔"))
        tables = {}
        for source, source_label in self.sources.items():
            for op in self.methods[source]:
                gwp_rule = _gwp_profiles().get((self.standard_id, source))
                columns = []
                for field in op.fields:
                    label = field.label
                    if field.key == "gwp" and gwp_rule:
                        if gwp_rule["status"] == "REQUIRED":
                            continue
                        label += f"（选填，缺省 {gwp_rule['value']}）"
                    columns.append((field.key, label, field.unit))
                tables[f"{source}__{op.key}"] = (
                    source_label + " · " + op.title,
                    (("activity_id", "活动明细（对象、批次或计量点）", ""),) + tuple(columns))
        for kind in self.separate_kinds:
            label, unit = DISCLOSURES[kind]
            tables[f"disclosure__{kind}"] = (label + "（单列）", (("label", "明细或方法说明", ""), ("value", label, unit)))
        self.FORM_SPEC = {"title": ENTERPRISE_NAMES[part] + "年度核算", "headers": tuple(headers), "tables": tables}

    def prepare_enterprise(self, header, tables):
        conditions = {k: yes_no(header.get(k), label) for k, label in self.condition_labels.items()}
        absent = choice_list(header.get("absent_sources"), self.sources, "不涉及的排放源", allow_none=True)
        rows = []
        disclosures = []
        for key, entries in tables.items():
            if key not in self.FORM_SPEC["tables"] or not isinstance(entries, (tuple, list)):
                raise ValueError("活动明细表与所选行业标准不一致。")
            source, method = key.split("__", 1)
            for row in entries:
                if not isinstance(row, Mapping):
                    raise ValueError("活动明细须分行填写。")
                if all(blank(v) for v in row.values()):
                    continue
                if source == "disclosure":
                    disclosures.append(dict(row, kind=method))
                    continue
                fields = dict(row)
                rows.append(dict(activity_id=fields.pop("activity_id", None), source=source, method=method, values=fields))
        return dict(year=year_number(header.get("year")), scope_confirmed=yes_no(header.get("scope_confirmed"), "核算边界"),
                    enterprise_name=header.get("enterprise_name") or "", conditions=conditions,
                    source_statuses={s: "absent" if s in absent else "present" for s in self.sources},
                    rows=rows, disclosures=disclosures)

    def _validate_boundary(self, payload):
        required = {"year", "scope_confirmed", "conditions", "source_statuses", "rows"}
        if (not isinstance(payload, Mapping) or required - payload.keys()
                or payload.keys() - required - {"enterprise_name", "disclosures"}):
            raise ValueError("请完整指定报告年度、企业边界、排放源状态和活动明细。")
        if payload["scope_confirmed"] is not True:
            raise ValueError(SCOPE_CONFIRMATION_REQUIRED)
        if payload.get("enterprise_name") is not None and not isinstance(payload["enterprise_name"], str):
            raise ValueError("企业名称应为文本。")
        conditions = payload["conditions"]
        if not isinstance(conditions, Mapping) or set(conditions) != set(self.condition_labels):
            raise ValueError("请逐项确认本行业的边界条件。")
        if conditions["has_other_standard_emissions"] is not False:
            raise ValueError("还有需其他标准计算的排放，本行业单独无法形成完整企业总量。")
        if self.part == 22 and conditions["has_biogas_flare"] is not False:
            raise ValueError("请确认火炬情况；有火炬时，式（14）（17）扣减口径尚待确定，无法形成企业总量。")
        if self.part == 23 and conditions["contracted_operations_reviewed"] is not True:
            raise ValueError("请核对边界内外包或机械租赁作业的燃料、购入及输出电热。")
        states = payload["source_statuses"]
        if (not isinstance(states, Mapping) or set(states) != set(self.sources)
                or any(v not in ("present", "absent") for v in states.values())):
            raise ValueError("请逐项确认各排放源是否涉及。")
        if not isinstance(payload["rows"], (tuple, list)) or not isinstance(payload.get("disclosures", []), (tuple, list)):
            raise ValueError("活动和单列信息需按行填写。")
        return year_number(payload["year"])

    def _activity(self, row, states, seen, gwps):
        if not isinstance(row, Mapping) or set(row) != {"source", "method", "activity_id", "values"}:
            raise ValueError("明细缺少排放源、方法、活动名称或数值。")
        source, key, activity, values = row["source"], row["method"], row["activity_id"], row["values"]
        if not isinstance(source, str) or states.get(source) != "present":
            raise ValueError("明细与已确认的排放源边界不一致。")
        if not isinstance(activity, str) or not activity.strip() or not isinstance(values, Mapping):
            raise ValueError("请填写可区分本期活动的名称和相应数值。")
        # A given animal cohort contributes to both enteric and manure lines. In
        # contrast, a particular foundry carbon input may be charged only once.
        pool = "carbon_input" if self.part == 21 and source in ("fuel", "metal_input", "pouring_auxiliary") else source
        identity = pool, unicodedata.normalize("NFKC", activity.strip()).casefold()
        if identity in seen:
            raise ValueError(f"同一笔活动“{activity.strip()}”已登记，请选择一种方法。")
        seen.add(identity)
        op = next((o for o in self.methods[source] if o.key == key), None)
        if op is None:
            raise ValueError(f"“{activity}”的取数方法不适用于本排放源。")
        known_heat = next((o for o in self.methods[source] if o.key == "steam_known"), None)
        try:
            values, chosen_gwp = _gwp_selection(self.standard_id, source, values)
            amount, steam = evaluate_activity(op, values, known_heat)
        except ValueError as exc:
            raise ValueError(f"“{activity.strip()}”：{exc}") from exc
        if source in DEDUCTION_SOURCES:
            amount = -amount
        gas = "CH₄" if source in CH4_SOURCES else "N₂O" if source in N2O_SOURCES else "CO₂"
        line = dict(label=self.sources[source] + " · " + activity.strip(), activity_id=activity.strip(), source=source,
                    source_key=source, line_key=line_key(source, activity.strip()), method=key, clause=op.clause, gas=gas, gas_id={"CH₄":"CH4","N₂O":"N2O","CO₂":"CO2"}[gas],
                    amount=str(amount), unit="tCO₂" if gas == "CO₂" else "tCO₂e")
        if gas != "CO₂":
            current = POLICY.parse(values["gwp"])
            basis = gas, chosen_gwp["selection_method"] == "STANDARD_REQUIRED"
            if basis in gwps and gwps[basis] != current:
                raise ValueError(f"同一年度、同一表征口径下 {gas} 的全球变暖潜势不一致。")
            gwps[basis] = current
            line["gas_mass_t"] = str(amount / current)
        else:
            line["gas_mass_t"] = str(amount)
        params = [dict(key=f.key, label=f.label, value=str(values[f.key]), unit=f.unit,
                       source=source, activity_id=activity.strip(), method=key, clause=op.clause)
                  for f in op.fields if f.key in PARAMETERS and f.key != "gwp"]
        if chosen_gwp is not None:
            params.append(dict(chosen_gwp, activity_id=activity.strip(), method=key, clause=op.clause))
        if steam is not None:
            params.append(dict(steam, source=source, activity_id=activity.strip(), method=key, clause=op.clause))
        return amount, line, params

    def calculate_enterprise(self, payload):
        year = self._validate_boundary(payload)
        states = payload["source_statuses"]
        seen, gwps = set(), {}
        lines, parameters = [], []
        subtotals = dict.fromkeys(self.sources, Decimal(0))
        purchased = Decimal(0)
        with localcontext(Context(prec=POLICY.precision, rounding=POLICY.rounding)):
            for row in payload["rows"]:
                value, detail, snaps = self._activity(row, states, seen, gwps)
                subtotals[row["source"]] += value
                lines.append(detail)
                parameters.extend(snaps)
                if row["source"] == "purchased_power":
                    purchased += POLICY.parse(row["values"]["energy"])
            missing = {s for s in self.sources if states[s] == "present"} - {r["source"] for r in lines}
            if missing:
                raise ValueError("已涉及的以下排放源缺少明细：" + "、".join(self.sources[s] for s in self.sources if s in missing))
            separate = validate_disclosures(payload.get("disclosures", []), self.separate_kinds, purchased)
            total = sum(subtotals.values(), Decimal(0))
            deducted = -sum((subtotals[s] for s in self.sources if s in DEDUCTION_SOURCES), Decimal(0))
        warnings = []
        if total < 0:
            warnings.append("扣减量高于正向排放量，请核对边界和购销方向。")
        if year <= 2025:
            warnings.append("所选自然年度包含本标准实施日前的日期。")
        return dict(standard_id=self.standard_id, standard_version="2024", algorithm_version=f"enterprise-{self.part}-1.0",
                    year=year, input_snapshot=_freeze(payload), parameter_snapshots=parameters, warnings=warnings,
                    lines=lines, source_totals={s: str(v) for s, v in subtotals.items()}, separate_information=separate,
                    total_unit="tCO₂" if self.part == 21 else "tCO₂e", total_tco2e=str(total), deduction_tco2e=str(deducted))


ENTERPRISES = {e.standard_id: e for e in (AnnualEnterprise(p) for p in (21, 22, 23, 25))}
