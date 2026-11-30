"""七项既有行业中除发电外的企业边界接入。发电用独立的燃煤月度输入。"""
from decimal import Decimal
from unicodedata import normalize

from .industry_reported_items_full import DISCLOSURES_BY_STANDARD
from .industry_enterprise_rows import (
    IndustryEnterprise, Table, activity, columns, common_tables, LINE_COLUMN, LOT_COLUMNS,
)
from .industry_existing import FORMULAS
from .industry_input_values import _number, _text


def _rules(part, version):
    standard_id = f"gbt_32151_{part}_{version}"
    return standard_id, {f.key: f for f in FORMULAS[standard_id]}


def _lot_reconciliation(ctx):
    lots = {}
    for key in ("fuel_solid", "reductant", "reductant_measured"):
        for row in ctx.tables[key]:
            lot = _text(row.get("lot"), "用途分账批次")
            if not lot and "lot_used" not in row:
                continue
            if not lot or "lot_used" not in row:
                raise ValueError("分用途时请同时填写批次编号以及同批实际耗用总量。")
            total = _number(row["lot_used"], "同批实际耗用总量")
            previous, running = lots.get(lot, (total, Decimal(0)))
            if previous != total:
                raise ValueError(f"批次 {lot} 的实际耗用总量有两个取值。")
            lots[lot] = total, running + _number(row["quantity"], "分用途耗用量")
    for name, (total, used) in lots.items():
        if total != used:
            raise ValueError(f"批次 {name} 的燃烧和还原用途用量合计与该批实际耗用总量不符。")


def _silicon():
    sid, rules = _rules(41, 2024)
    tables = common_tables(rules, heat_by_mass=True, extra_fuel=LOT_COLUMNS)
    for key in ("reductant", "reductant_measured", "electrode", "carbonate", "urea"):
        tables[key] = activity(rules[key], "过程排放", extra=LOT_COLUMNS if key.startswith("reductant") else ())
    return IndustryEnterprise(sid, "工业硅生产企业年度核算", "tCO₂", rules, tables, special=_lot_reconciliation)


_PRODUCTION_HEADERS = (
    ("purchased_green_mwh", "外购绿电（已含在购入电量，单独报告）", "MWh"),
    ("production_scope_confirmed", "同时核对完整生产线范围（是或否，选填）", ""),
)
_PRODUCTION_LINE = (("production_line", "生产线名称", ""),)


def _require_enterprise_activities(ctx, scope):
    if not ctx.lines and any(Decimal(row["amount"]) != 0 for row in ctx.secondary_results):
        raise ValueError(f"已填报非零{scope}排放，请核对并补充企业边界活动明细。")


def _production_scope(ctx):
    if "purchased_green_mwh" in ctx.payload:
        purchased = sum((_number(r.get("quantity"), "购入电量") for r in ctx.tables["bought_power"]), Decimal(0))
        green = _number(ctx.payload["purchased_green_mwh"], "外购绿电")
        if green > purchased:
            raise ValueError("单独报告的外购绿电不能超过企业购入电量。")
        ctx.separate_items["purchased_green_mwh"] = str(green)
    rows = ctx.tables["production_power"]
    confirmation = ctx.payload.get("production_scope_confirmed", False)
    if not isinstance(confirmation, bool):
        raise ValueError("请明确是否已确认生产线核算边界。")
    if not confirmation:
        if rows or ctx.line_allocations:
            ctx.warnings.append("已保存生产线归属；本次只核算企业范围，生产线汇总待确认。")
        return
    if not rows:
        raise ValueError("生产线口径需逐线填写电量，确无耗电时可填写零。")
    seen = set()
    for row in rows:
        name = _text(row.get("production_line"), "生产线名称", required=True)
        if name in seen:
            raise ValueError(f"生产线 {name} 的净耗电量重复。")
        seen.add(name)
        net = ctx.run(row, ctx.definition.rules["production_net_power"])
        ef = _number(row.get("factor"), "全国电网年平均供电因子")
        ctx.parameter(row, "production_factor", "生产用电因子", ef, "tCO₂/MWh")
        ctx.parameter(row, "production_net_mwh", "生产线净电量", net, "MWh", "计算")
        direct = ctx.line_allocations.get(name, Decimal(0))
        ctx.secondary_results.append({"label": name, "amount": str(direct + net * ef), "unit": "tCO₂",
                                     "production_direct_tco2": str(direct), "net_power_mwh": str(net),
                                     "electricity_tco2": str(net * ef)})
    if set(ctx.line_allocations) - seen:
        raise ValueError("分配了燃料或过程活动的生产线缺少对应的电力记录。")
    _require_enterprise_activities(ctx, "生产线")


def _production_power(rules):
    return Table("生产线净耗电（单独核算）",
                 _PRODUCTION_LINE + columns(rules["production_net_power"])
                 + (("factor", "全国电网年平均供电因子", "tCO₂/MWh"),))


def _glass():
    sid, rules = _rules(7, 2023)
    tables = common_tables(rules, extra_fuel=LINE_COLUMN)
    for key in ("carbon_powder", "carbonate_component"):
        tables[key] = activity(rules[key], "过程排放", extra=LINE_COLUMN)
    tables["production_power"] = _production_power(rules)
    implementation = IndustryEnterprise(sid, "平板玻璃生产企业及生产线年度核算", "tCO₂", rules, tables,
                              headers=_PRODUCTION_HEADERS, special=_production_scope,
                              disclosures=DISCLOSURES_BY_STANDARD[sid])
    implementation.algorithm_version = "GBT-32151-7-2023-ENTERPRISE-2"
    return implementation


def _clinker_activities(ctx):
    ref = ctx.definition.rules
    origins = {row["id"]: [Decimal(0), Decimal(0)] for key in ("clinker", "clinker_inventory") for row in ctx.tables[key]}
    for row in ctx.tables["alternative"]:
        identifier = _text(row.get("clinker_id"), "关联熟料编号", required=True)
        if identifier not in origins:
            raise ValueError("替代原料未关联本期熟料明细；请核对熟料编号。")
        for i, key in enumerate(("cao_pct", "mgo_pct")):
            percent = _number(row.get(key), "替代原料氧化物含量（无检测数据时请明确填零）", maximum=100)
            oxide = ref["alternative_oxide"].calculate({"quantity": row.get("quantity"), "oxide_pct": percent})
            ctx.parameter(row, key, "替代原料 CaO 含量" if i == 0 else "替代原料 MgO 含量", percent, "%")
            origins[identifier][i] += oxide
    for key in ("clinker", "clinker_inventory"):
        for row in ctx.tables[key]:
            mass = (ctx.run(row, ref["clinker_produced"]) if key == "clinker_inventory"
                    else _number(row.get("clinker_t"), "熟料产量"))
            cao, mgo = origins[row["id"]]
            adopted = {"clinker_t": mass, "cao_pct": row.get("cao_pct"), "mgo_pct": row.get("mgo_pct"),
                       "alternative_cao_t": cao, "alternative_mgo_t": mgo}
            amount = ctx.run(row, ref["clinker_process"], adopted)
            ctx.parameter(row, "alternative_cao_t", "非碳酸盐来源 CaO", cao, "t", "计算")
            ctx.parameter(row, "alternative_mgo_t", "非碳酸盐来源 MgO", mgo, "t", "计算")
            ctx.emit(row, "过程排放", amount, ref["clinker_process"].clause)
    for name in ("alternative_fuel_note", "waste_note"):
        note = _text(ctx.payload.get(name), "单独报告事项")
        if note:
            ctx.separate_items[name] = note
    _production_scope(ctx)
    _cement_alternative_fuels(ctx)


_CEMENT_ALTERNATIVE_FUEL_RULES = ("alternative_fuel_heat", "alternative_fuel_mass")


def _cement_alternative_fuels(ctx):
    details = []
    scopes_by_material = {}
    for key in _CEMENT_ALTERNATIVE_FUEL_RULES:
        rule = ctx.definition.rules[key]
        for row in ctx.tables[key]:
            name = _text(row.get("material_name"), "替代燃料或废弃物名称", required=True)
            scope = _text(row.get("production_line"), "所属熟料生产线")
            material_scopes = scopes_by_material.setdefault(normalize("NFKC", name).casefold(), set())
            scope_key = normalize("NFKC", scope).casefold()
            if scope_key in material_scopes or "" in material_scopes or (not scope_key and material_scopes):
                raise ValueError(f"“{name}”重复填报：同一口径只能选择一种方法，企业合计与逐线用量请选择其一。")
            material_scopes.add(scope_key)
            amount = ctx.run(row, rule)
            details.append({
                "label": f"{scope} · {name}" if scope else name,
                "value": str(amount), "unit": rule.unit, "clause": rule.clause,
                "source": row.get("source_note", ""), "rule_id": rule.key,
            })
    if details:
        total = sum((Decimal(row["value"]) for row in details), Decimal(0))
        ctx.separate_information.extend([
            {"label": "替代燃料和协同处置废弃物燃烧排放合计", "value": str(total),
             "unit": "tCO₂", "clause": "附录 E"},
            *details,
        ])


class _CementEnterprise(IndustryEnterprise):
    def calculate_enterprise(self, payload):
        result = super().calculate_enterprise(payload)
        rules = {row.get("rule_id") for row in result.get("separate_information", ())}
        result["rule_ids"] = [self.algorithm_version, *(key for key in _CEMENT_ALTERNATIVE_FUEL_RULES if key in rules)]
        return result


def _cement():
    sid, rules = _rules(8, 2023)
    tables = common_tables(rules, extra_fuel=LINE_COLUMN)
    oxide = (("cao_pct", "熟料 CaO 含量", "%"), ("mgo_pct", "熟料 MgO 含量", "%"))
    tables.update({
        "clinker": Table("熟料实测产量与成分", LINE_COLUMN + (("clinker_t", "熟料产量", "t"),) + oxide),
        "clinker_inventory": Table("熟料产量按消耗、出厂和库存校核", LINE_COLUMN + columns(rules["clinker_produced"]) + oxide),
        "alternative": Table("非碳酸盐替代原料（对应熟料）", (
            ("clinker_id", "关联熟料明细编号", ""), ("quantity", "该替代原料耗量", "t"),
            ("cao_pct", "该原料 CaO 含量（未检测填零）", "%"), ("mgo_pct", "该原料 MgO 含量（未检测填零）", "%"))),
        "production_power": _production_power(rules),
    })
    for key in _CEMENT_ALTERNATIVE_FUEL_RULES:
        rule = rules[key]
        tables[key] = Table(rule.title + "（单列）",
                            (("material_name", "替代燃料或废弃物名称", ""),) + LINE_COLUMN + columns(rule))
    headers = _PRODUCTION_HEADERS + (("alternative_fuel_note", "替代燃料单独报告说明（选填）", ""),
                                     ("waste_note", "协同处置废弃物单独报告说明（选填）", ""))
    implementation = _CementEnterprise(sid, "水泥生产企业及熟料生产线年度核算", "tCO₂", rules, tables,
                                       headers=headers, special=_clinker_activities,
                                       disclosures=DISCLOSURES_BY_STANDARD[sid])
    implementation.algorithm_version = "GBT-32151-8-2023-ENTERPRISE-2"
    previous = implementation.FORM_SPEC.get("legacy_omitted_tables", ())
    implementation.FORM_SPEC["legacy_omitted_tables"] = (*previous, *_CEMENT_ALTERNATIVE_FUEL_RULES)
    return implementation





def _coke_activities(ctx):
    rules = ctx.definition.rules
    ovens = {}
    for key, kind in (("regular_feed", "常规或半焦炉"), ("recovery_feed", "热回收焦炉")):
        for row in ctx.tables[key]:
            name = _text(row.get("oven"), "炉组名称", required=True)
            furnace = ovens.setdefault(name, {"kind": kind, "row": row, "feed": Decimal(0), "coke": Decimal(0),
                                               "gas": Decimal(0), "byproduct": Decimal(0), "products": 0,
                                               "gas_volume": Decimal(0), "returned": Decimal(0), "returned_carbon": Decimal(0)})
            if furnace["kind"] != kind:
                raise ValueError(f"炉组 {name} 同时归入两种炉型，请分开实际设备和物流。")
            furnace["feed"] += ctx.run(row, rules["carbon_solid"])
    for key, target, rule in (("coke_output", "coke", "carbon_solid"),
                              ("recovered_oven_gas", "gas", "carbon_gas"), ("byproduct", "byproduct", "carbon_solid")):
        for row in ctx.tables[key]:
            name = _text(row.get("oven"), "对应炉组", required=True)
            if name not in ovens:
                raise ValueError(f"炉组 {name} 的产品没有对应原料投入。")
            furnace = ovens[name]
            if target != "coke" and furnace["kind"] == "热回收焦炉":
                raise ValueError("热回收焦炉式（4）扣除焦炭碳量；回收煤气及其他副产品请核对炉型和归属。")
            furnace[target] += ctx.run(row, rules[rule])
            if target == "coke":
                furnace["products"] += 1
            if target == "gas":
                furnace["gas_volume"] += _number(row["quantity"], "回收煤气量")
    for row in ctx.tables["oven_gas"]:
        name = _text(row.get("from_oven"), "回炉煤气原炉组")
        if name:
            if name not in ovens or ovens[name]["kind"] == "热回收焦炉":
                raise ValueError("回炉煤气须关联已填报回收煤气的常规或半焦炉。")
            furnace = ovens[name]
            furnace["returned"] += _number(row.get("quantity"), "回炉煤气量")
            furnace["returned_carbon"] += _number(row.get("quantity"), "回炉煤气量") * _number(row.get("carbon_per_unit"), "煤气含碳量")
    for name, furnace in ovens.items():
        row = furnace["row"]
        if not furnace["products"]:
            raise ValueError(f"炉组 {name} 缺少焦炭产出记录；当期无产出请明确填零。")
        if furnace["returned"] > furnace["gas_volume"] or furnace["returned_carbon"] > furnace["gas"]:
            raise ValueError(f"炉组 {name} 回炉煤气超过该炉组净化回收的同一股煤气。")
        values = {"feed_carbon": furnace["feed"], "coke_carbon": furnace["coke"]}
        if furnace["kind"] == "热回收焦炉":
            rule, group = rules["recovery_oven"], "燃料燃烧"
        else:
            rule, group = rules["regular_coking"], "过程排放"
            values.update(recovered_gas_carbon=furnace["gas"], byproduct_carbon=furnace["byproduct"])
        amount = ctx.run(row, rule, values)
        if amount < 0:
            ctx.warnings.append(f"炉组 {name} 的产出碳量高于投入，请复核期间与物料归属。")
        ctx.emit(row, group, amount, rule.clause, suffix="-balance", label=f"{name}（{furnace['kind']}碳平衡）")
    if "purchased_green_mwh" in ctx.payload:
        green = _number(ctx.payload["purchased_green_mwh"], "外购绿电")
        purchased = sum((_number(row["quantity"], "购入电量") for row in ctx.tables["bought_power"]), Decimal(0))
        if green > purchased:
            raise ValueError("单列的外购绿电超过总购入量。")
        ctx.separate_items["purchased_green_mwh"] = str(green)
    note = _text(ctx.payload.get("other_ccus_note"), "其他 CCUS 活动")
    if note:
        ctx.separate_items["other_ccus_note"] = note


def _coke():
    sid, rules = _rules(13, 2023)
    tables = common_tables(rules, fuels=False, heat_by_mass=True)
    join_oven = (("oven", "对应炉组", ""),)
    for key, label, rule_key in (
        ("regular_feed", "常规或半焦炉入炉原料", "carbon_solid"), ("recovery_feed", "热回收焦炉入炉原料", "carbon_solid"),
        ("coke_output", "各炉组焦炭产出", "carbon_solid"), ("recovered_oven_gas", "常规或半焦炉净化回收煤气（含回炉部分）", "carbon_gas"),
        ("byproduct", "常规或半焦炉其他副产品", "carbon_solid"),
    ):
        tables[key] = Table(label, join_oven + columns(rules[rule_key]))
    tables["oven_gas"] = activity(rules["oven_gas"], "燃料燃烧", extra=(("from_oven", "回炉煤气原炉组（外购可留空）", ""),))
    for key in ("other_solid", "other_gas"):
        tables[key] = activity(rules[key], "燃料燃烧")
    tables["desulfurization"] = activity(rules["desulfurization"], "过程排放")
    for key in ("recovered_gas", "recovered_liquid"):
        tables[key] = activity(rules[key], "回收自用扣减", deduct=True)
    return IndustryEnterprise(sid, "独立焦化企业年度核算", "tCO₂", rules, tables,
                              headers=(_PRODUCTION_HEADERS[0], ("other_ccus_note", "其他 CCUS 单独报告说明（选填）", "")),
                              special=_coke_activities)


def _no_open_issue(ctx, field, message):
    answer = ctx.payload.get(field)
    if isinstance(answer, str):
        answer = answer.strip()
    if answer in ("无", "否", False):
        return
    if answer in ("有", "是", True):
        raise ValueError(message)
    raise ValueError("请明确本期疑点活动是否发生（有或无）。")


def _nonfossil_power(ctx, *, aluminium):
    # Both standards distinguish adopted factors from paperwork; the ownership condition is required for zero.
    for row in ctx.tables["bought_power"]:
        kind = _text(row.get("power_category"), "购电属性")
        factor = _number(row.get("factor"), "购电采用因子")
        if not kind:
            if factor == 0 and _number(row.get("quantity"), "购入电量") != 0:
                raise ValueError("采用零因子时请说明直供未并网或已执行结算的非化石用电属性。")
            continue
        if kind not in ("常规", "未并网非化石直供", "已执行结算的市场化非化石电"):
            raise ValueError("购电属性应选择常规、未并网非化石直供或已执行结算的市场化非化石电。")
        if kind == "常规" and factor == 0 and _number(row.get("quantity"), "购入电量") != 0:
            raise ValueError("常规网电使用零因子时请核对电力属性。")
        if not aluminium and kind == "已执行结算的市场化非化石电" and factor != 0:
            raise ValueError("市场化非化石电按附录 B 采用零因子或按需求方要求单独核算；请明确企业与单报口径。")
        if (kind == "未并网非化石直供" or (aluminium and kind == "已执行结算的市场化非化石电")) and factor != 0:
            raise ValueError("所选非化石电力属性对应本标准的零因子，请核对采用值。")


def _unique_columns(*groups):
    result = {}
    for group in groups:
        for field in group:
            result.setdefault(field[0], field)
    return tuple(result.values())


def _aluminium_activities(ctx):
    _no_open_issue(ctx, "ccus", "本期涉及封存或利用，6.1 d) 与式（1）的扣减口径待确认，企业合计暂不出具。")
    _nonfossil_power(ctx, aluminium=True)
    rules = ctx.definition.rules
    for key, pfc_key in (("electrolysis_slope", "pfc_slope"), ("electrolysis_measured", "pfc_measured")):
        for row in ctx.tables[key]:
            anode = ctx.run(row, rules["anode_consumption"])
            pfc = ctx.run(row, rules[pfc_key])
            label = ctx.row_labels[row["id"]]
            ctx.emit(row, "过程排放", anode, rules["anode_consumption"].clause, suffix="-anode", label=label + " 阳极净耗")
            ctx.emit(row, "过程排放", pfc, rules[pfc_key].clause, suffix="-pfc", label=label + " 阳极效应", gas_id="CO2e", unit="tCO₂e")
    batches = set()
    for key in ("baking_balance", "baking_components"):
        for row in ctx.tables[key]:
            batch = _text(row.get("batch"), "同一焙烧批次或期间编号", required=True)
            if batch in batches:
                raise ValueError("同一焙烧批次只能采用一次质量守恒法或分项法。")
            batches.add(batch)
            for rule_key in (("baking_balance",) if key == "baking_balance" else ("pitch_volatile", "packing_loss")):
                rule = rules[rule_key]
                ctx.emit(row, "预焙阳极生产", ctx.run(row, rule), rule.clause, suffix="-" + rule_key,
                         label=f"{batch} {rule.title}")
    ctx.warnings.append("氧化铝和电解铝工序范围文字与式（E.1）（E.2）的电热项有差异，本结果列企业边界。")


def _aluminium():
    sid, rules = _rules(4, 2026)
    tables = common_tables(rules)
    tables["bought_power"] = activity(rules["bought_power"], "购入电热",
                                      extra=(("power_category", "购电属性（零因子需填写）", ""),))
    for key in ("carbonate", "urea", "anode_calcination"):
        tables[key] = activity(rules[key], "预焙阳极生产" if key == "anode_calcination" else "过程排放")
    for key, title, pfc_key in (("electrolysis_slope", "电解铝阳极消耗和阳极效应（斜率法）", "pfc_slope"),
                                ("electrolysis_measured", "电解铝阳极消耗和阳极效应（已确定两气体因子）", "pfc_measured")):
        tables[key] = Table(title, _unique_columns(columns(rules["anode_consumption"]), columns(rules[pfc_key])))
    batch = (("batch", "焙烧批次或期间编号", ""),)
    tables["baking_balance"] = Table("预焙阳极焙烧（质量守恒法）", batch + columns(rules["baking_balance"]))
    tables["baking_components"] = Table("预焙阳极焙烧（挥发分及填充料分项法）",
                                        batch + _unique_columns(columns(rules["pitch_volatile"]), columns(rules["packing_loss"])))
    return IndustryEnterprise(sid, "铝冶炼企业年度核算", "tCO₂e", rules, tables, headers=(
        ("ccus", "本期是否涉及二氧化碳封存或利用（有或无）", ""),
    ), special=_aluminium_activities)


_PROCESS_NAMES = ("焦化", "烧结", "球团", "炼铁", "转炉炼钢", "电炉炼钢")


def _steel_processes(ctx):
    enabled = ctx.payload.get("process_scope_confirmed", False)
    if not isinstance(enabled, bool):
        raise ValueError("请明确是否核对工序边界。")
    keys = ("process_in_solid", "process_in_gas", "process_out_solid", "process_out_gas",
            "process_generation_solid", "process_generation_gas")
    if not enabled:
        if any(ctx.tables[k] for k in keys):
            ctx.warnings.append("工序台账已保存，本次只核算企业范围。")
        return
    if not any(ctx.tables[k] for k in keys):
        raise ValueError("已选择工序核对，请填写各适用工序的输入输出。")
    balances, generation = {}, {}
    rules = ctx.definition.rules
    for key in keys:
        for row in ctx.tables[key]:
            name = _text(row.get("process"), "工序或设施名称", required=True)
            if "generation" in key:
                rule = rules["process_power_solid" if key.endswith("solid") else "process_power_gas"]
                generation[name] = generation.get(name, Decimal(0)) + ctx.run(row, rule)
            else:
                if name not in _PROCESS_NAMES:
                    raise ValueError("主要工序请选择焦化、烧结、球团、炼铁、转炉炼钢或电炉炼钢。")
                rule = rules["process_solid_carbon" if key.endswith("solid") else "process_gas_carbon"]
                pair = balances.setdefault(name, [Decimal(0), Decimal(0)])
                pair[1 if "_out_" in key else 0] += ctx.run(row, rule)
    for name, (in_carbon, out_carbon) in balances.items():
        amount = rules["process_balance"].calculate({"input_carbon": in_carbon, "output_carbon": out_carbon})
        ctx.secondary_results.append({"label": name, "amount": str(amount), "unit": "tCO₂",
                                     "input_carbon_t": str(in_carbon), "output_carbon_t": str(out_carbon)})
    ctx.secondary_results.extend({"label": f"{name} 掺烧发电设施", "amount": str(amount), "unit": "tCO₂"}
                                 for name, amount in generation.items())
    _require_enterprise_activities(ctx, "工序")


def _steel_activities(ctx):
    _no_open_issue(ctx, "electrode_overlap", "本期涉及式（8）（9）外购电极归属疑点，钢铁企业合计暂不出具。")
    _nonfossil_power(ctx, aluminium=False)
    rules = ctx.definition.rules
    for key, stock_key, source_key, group in (
        ("fuel_stock_solid", "fuel_consumption", "fuel_solid", "燃料燃烧"),
        ("fuel_stock_gas", "gas_consumption", "fuel_gas", "燃料燃烧"),
        ("flux_stock", "fuel_consumption", "flux", "过程排放"),
        ("electrode_stock", "fuel_consumption", "electrode", "过程排放"),
    ):
        for row in ctx.tables[key]:
            if key == "electrode_stock" and _text(row.get("origin"), "电极来源", required=True) != "自产":
                raise ValueError("当前电极消耗仅支持已确认自产的电极；外购且用于电炉或精炼的电极归属待确认。")
            consumed = ctx.run(row, rules[stock_key])
            ctx.parameter(row, "consumed", "按式（4）推算的耗用量", consumed, rules[stock_key].unit, "计算")
            result = ctx.run(row, rules[source_key], dict(row) | {"quantity": consumed})
            ctx.emit(row, group, result, rules[source_key].clause)
    for row in ctx.tables["purchased_carbon_material"]:
        category = _text(row.get("material_kind"), "外购含碳原料种类", required=True)
        if "电极" in category:
            raise ValueError("外购电极涉及式（8）（9）归属疑点，暂不出具企业合计。")
        rule = rules["purchased_carbon_material"]
        ctx.emit(row, "过程排放", ctx.run(row, rule), rule.clause)
    for row in ctx.tables["stored_product"]:
        product = ctx.run(row, rules["solid_product"])
        result = ctx.run(row, rules["stored_carbon"], {"quantity": product, "factor": row.get("factor")})
        ctx.parameter(row, "produced", "按式（17）推算的固碳产品产量", product, "t", "计算")
        ctx.emit(row, "固碳产品扣减", result, "5.2.6 式（16）（17）", deduct=True)
    _steel_processes(ctx)


def _steel():
    sid, rules = _rules(5, 2026)
    tables = common_tables(rules, fuels=False, heat_by_mass=True)
    tables["bought_power"] = activity(rules["bought_power"], "购入电热",
                                      extra=(("power_category", "购电属性（零因子需填写）", ""),))
    for key, title, stock_key, emission_key in (
        ("fuel_stock_solid", "固液燃料（购销存）", "fuel_consumption", "fuel_solid"),
        ("fuel_stock_gas", "气体燃料（购销存）", "gas_consumption", "fuel_gas"),
        ("flux_stock", "碳酸盐熔剂（购销存）", "fuel_consumption", "flux"),
        ("electrode_stock", "归属明确的电极（购销存）", "fuel_consumption", "electrode"),
    ):
        factors = tuple(c for c in columns(rules[emission_key]) if c[0] != "quantity")
        origin = (("origin", "电极来源（自产）", ""),) if key == "electrode_stock" else ()
        tables[key] = Table(title, columns(rules[stock_key]) + factors + origin)
    tables["purchased_carbon_material"] = Table("外购非电极含碳原料（购入量）", (
        ("material_kind", "含碳原料种类", ""), *columns(rules["purchased_carbon_material"])))
    tables["stored_product"] = Table("固碳产品产量及扣减", columns(rules["solid_product"])
                                      + (("factor", "该产品固碳因子", "tCO₂/t"),))
    for key, title, rule_key in (
        ("process_in_solid", "工序固液燃料输入", "process_solid_carbon"),
        ("process_in_gas", "工序气体燃料输入", "process_gas_carbon"),
        ("process_out_solid", "工序固液燃料输出", "process_solid_carbon"),
        ("process_out_gas", "工序气体燃料输出", "process_gas_carbon"),
        ("process_generation_solid", "掺烧发电设施固液燃料", "process_power_solid"),
        ("process_generation_gas", "掺烧发电设施气体燃料", "process_power_gas"),
    ):
        tables[key] = Table(title + "（单独核对）", (("process", "主要工序或发电设施名称", ""),) + columns(rules[rule_key]))
    implementation = IndustryEnterprise(sid, "钢铁生产企业及主要工序年度核算", "tCO₂e", rules, tables, headers=(
        ("electrode_overlap", "本期是否涉及外购并用于电炉或精炼的电极（有或无）", ""),
        ("process_scope_confirmed", "同时核对已填工序边界（是或否，选填）", ""),
    ), special=_steel_activities)
    implementation.algorithm_version = "GBT-32151-5-2026-ENTERPRISE-2"
    return implementation


ENTERPRISES = {d.standard_id: d for d in (_silicon(), _glass(), _cement(), _coke(), _aluminium(), _steel())}
