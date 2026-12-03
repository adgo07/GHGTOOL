"""Standard-specific projections for aluminium B.1 and the energy tables of building materials."""
from decimal import Decimal, localcontext

from packages.standards.industry_formula import POLICY
from .types import ReportCell, ReportRow, ReportSection, ReportTable


def _table(key, title, columns, values, footnotes=()):
    return ReportTable(key, title, columns, tuple(
        ReportRow(tuple(ReportCell(str(value)) for value in row)) for row in values
    ), footnotes=footnotes)


def refrigerant_appendix(raw, trace, provenance):
    adopted = raw.get("adopted_input", {}).get("tables", {})
    if not raw.get("header", {}).get("scope_confirmed") or "refrigerant" not in adopted:
        return ()
    results = {line["source_id"]: line for line in trace["lines"] if line.get("source_key") == "refrigerant"}
    parameters = {p["line_id"]: p for p in provenance.get("parameters", ()) if p.get("key") == "gwp" and p.get("line_id")}
    rows, notes = [], []
    for row in adopted["refrigerant"]:
        result = results.get(row["id"])
        if result is None:
            return ()
        code = row.get("refrigerant_code")
        name = (row.get("label") if code in (None, "其他混合物") else code) or "原始记录未注明冷媒类型"
        parameter = parameters.get(row["id"], {})
        gwp = parameter.get("value", row.get("gwp", "未记录"))
        rows.append((name, row["added"], gwp, row["recovered"], result["amount"]))
        notes.append(f"{name}　({row['added']} − {row['recovered']}) × {gwp} = {result['amount']} tCO₂e")
        if parameter.get("source") and parameter["source"] != row.get("source_note"):
            notes.append(parameter["source"])
        if row.get("source_note"):
            notes.append(row["source_note"])
    for row in adopted.get("verified_components", ()):
        if row.get("refrigerant") not in (None, ""):
            rows.append((row.get("label") or "外部已核冷媒分项", "见外部底表", "见外部底表", "见外部底表", row["refrigerant"]))
    table = _table("refrigerant-b3", "表 B.3　冷媒活动数据和排放数据一览表",
                   ("冷媒类型", "补充量（t）", "GWP₁₀₀", "回收转移量（t）", "二氧化碳排放当量（tCO₂e）"),
                   rows or [("经边界确认，本期无冷媒逸散活动", "—", "—", "—", "—")], notes)
    return (ReportSection("refrigerant-annex", "冷媒逸散附表", (table,)),)


def aluminium_summary(record, trace):
    categories = (
        ("直接排放", "化石燃料燃烧", ("fuel_solid", "fuel_gas")),
        ("过程排放", "预焙阳极消耗", ("electrolysis_measured-anode", "electrolysis_slope-anode")),
        ("过程排放", "阳极效应", ("electrolysis_measured-pfc", "electrolysis_slope-pfc")),
        ("过程排放", "碳酸盐分解（软件补充）", ("carbonate",)),
        ("过程排放", "尿素脱硝（软件补充）", ("urea",)),
        ("过程排放", "自产预焙阳极焙烧（软件补充）",
         ("baking_balance-baking_balance", "baking_components-pitch_volatile", "baking_components-packing_loss")),
        ("间接排放", "购入电力", ("bought_power",)),
        ("间接排放", "购入热力", ("bought_heat",)),
        ("需扣除排放", "输出电力", ("sold_power",)),
        ("需扣除排放", "输出热力", ("sold_heat",)),
    )
    rows = []
    used = set()
    for group, label, keys in categories:
        items = [line for line in trace["lines"] if line["source_key"] in keys]
        for line in items:
            used.add(line["line_key"])
            description = label if len(items) == 1 else f"{label} · {line['label']}"
            pfc = line["gas_id"] == "CO2e"
            rows.append((group, description, "—" if pfc else line["amount"], line["amount"] if pfc else "—"))
        if not items:
            rows.append((group, label, "—", "—"))
    for line in trace["lines"]:
        if line["line_key"] not in used:
            rows.append((line["group"], line["label"], line["amount"] if line["gas_id"] == "CO2" else "—",
                         "—" if line["gas_id"] == "CO2" else line["amount"]))
    rows.append(("企业合计", f"{record.calculation_result.total_amount} {record.calculation_result.total_unit}", "—", "—"))
    return _table("aluminium-b1", "表 B.1　报告主体年度温室气体排放量",
                  ("排放类别", "项目", "二氧化碳（tCO₂）", "全氟化碳（tCO₂e）"), rows,
                  ("按企业边界列示。软件补充行参与企业总量，输出分项以负号列示。",))


def energy_annex(record, raw, trace, provenance):
    part = int(record.standard_id.split("_")[2])
    gypsum = part == 39
    adopted = raw.get("adopted_input", {}).get("tables")
    if not isinstance(adopted, dict) or not raw["header"].get("scope_confirmed"):
        return ()
    components = [("fuel", "化石燃料燃烧"), ("power_in", "购入电力"), ("heat_in", "购入热力")]
    if part in (35, 36, 37):
        components.insert(1, ("process", "过程二氧化碳排放"))
    if part == 37:
        components.insert(2, ("gangue", "煤矸石替代原燃料燃烧"))
    if not gypsum:
        components.extend((("power_out", "输出电力"), ("heat_out", "输出热力")))
    breakdown = []
    totals = {}
    for key, caption in components:
        lines = [line for line in trace["lines"] if line.get("component") == key]
        groups = {line["group"] for line in lines}
        if len(groups) > 1 or not groups.issubset(trace["subtotals"]):
            return ()
        amount = trace["subtotals"][next(iter(groups))] if groups else "0"
        totals[key] = amount
        breakdown.append((caption, amount))
    with localcontext(POLICY.context()):
        direct = sum(Decimal(totals.get(k, "0")) for k in ("fuel", "process", "gangue"))
    breakdown.extend((("不含购入及输出电热的总量", str(direct)),
                      ("含购入及输出电热的总量", str(record.calculation_result.total_amount))))
    result = _table("energy-b1", "表 B.1　报告主体年度排放量", ("排放源类型", "排放量（tCO₂）"), breakdown)
    sources = {(p["role"], p["row_number"]): p.get("source") or p.get("location")
               for p in provenance.get("parameters", ()) if p.get("role") and p.get("row_number")}
    verified = adopted.get("verified_components", ())

    def external_rows(keys, count):
        return [(f"{row.get('label') or '外部已核分项'} · {caption}（原始明细见导出补录底表）", *("—",) * (count - 1))
                for row in verified for key, caption in components if key in keys and row.get(key) not in ("", None)]

    rows = []
    steps = []
    lines = {(line.get("source_key"), line.get("source_id")): line for line in trace["lines"]}
    for key, unit in (("fuel_mass", "t"), ("fuel_gas", "万Nm³")):
        for index, row in enumerate(adopted.get(key, ()), 1):
            label = row.get("label") or f"燃料第 {index} 行"
            rows.append((label, row["amount"], unit, row["ncv"], row.get("source_note") or "见活动数据凭证",
                         row["carbon"], row["oxidation"], sources.get((f"{key}.oxidation", index)) or "原记录未注明"))
            if line := lines.get((key, row.get("id"))):
                steps.append(f"{label}：{row['amount']} × {row['ncv']} × {row['carbon']} × {row['oxidation']}/100 × 44/12 = {line['amount']} {line['unit']}。")
    rows.extend(external_rows({"fuel"}, 8))
    fuel = _table("energy-b2", "表 B.2　化石燃料燃烧活动数据和排放因子",
                  ("燃料品种", "消耗量", "计量单位", "低位发热量（GJ/计量单位）", "热值来源", "单位热值含碳量（tC/GJ）",
                   "碳氧化率（%）", "氧化率来源"),
                  rows or [("本期无该项活动", *("—",) * 7)], footnotes=tuple(steps))
    tables = [result, fuel]
    if part in (35, 36, 37):
        if part == 37:
            gangue_rows = [(row.get("label") or "煤矸石", row["amount"], row["ncv"], row.get("source_note") or "见活动数据凭证",
                            row["carbon"], row["oxidation"], sources.get(("gangue.oxidation", index)) or "见因子来源")
                           for index, row in enumerate(adopted.get("gangue", ()), 1)]
            gangue_rows.extend(external_rows({"gangue"}, 7))
            tables.append(_table("energy-b3", "表 B.3　煤矸石燃烧活动数据和排放因子",
                                 ("品种", "消费量（t）", "低位发热量（GJ/t）", "热值来源", "单位热值含碳量（tC/GJ）", "碳氧化率（%）", "氧化率来源"),
                                 gangue_rows or [("本期无该项活动", *("—",) * 6)]))
        process_number = 4 if part == 37 else 3
        values, equations = [], []
        if part == 37:
            columns = ("碳酸盐原料种类", "干基用量（t）", "碳酸钙质量分数（%）", "碳酸镁质量分数（%）")
            for row in adopted.get("brick_carbonate", ()):
                with localcontext(POLICY.context()):
                    calcium = Decimal(row["cao"]) * 100 / 56
                    magnesium = Decimal(row["mgo"]) * 84 / 40
                values.append((row.get("label") or "制砖原料", row["mass"], str(calcium), str(magnesium)))
                line = lines["brick_carbonate", row["id"]]
                equations.append(f"{row['mass']} × ({row['cao']} × 44/56 + {row['mgo']} × 44/40)/100 = {line['amount']} tCO₂。")
        elif part == 35:
            columns = ("原料或批次", "原料用量（t）", "碳酸盐种类", "质量分数（%）", "质量分数来源", "排放因子（tCO₂/t）", "分解比例（%）", "分解比例来源")
            for index, row in enumerate(adopted.get("carbonate", ()), 1):
                entry = raw["tables"]["carbonate"][index - 1]
                values.append((row.get("label") or "碳酸盐原料", row["mass"], entry.get("carbonate_species") or "见原料凭证",
                               row["fraction"], entry.get("source_note") or "见组分检测凭证", row["factor"], row["decomposed"],
                               sources.get(("carbonate.decomposed", index)) or "见分解比例依据"))
                line = lines["carbonate", row["id"]]
                equations.append(f"{row['mass']} × {row['fraction']}/100 × {row['factor']} × {row['decomposed']}/100 = {line['amount']} tCO₂。")
        else:
            columns = ("项目", "参数名称", "量值", "单位")
            for key in ("carbonate", "carbon_oxidation", "direct_co2"):
                for row in adopted.get(key, ()):
                    label = row.get("label") or "过程原料"
                    for field, caption, unit in (("mass", "消耗量", "t"), ("fraction", "碳酸盐质量分数", "%"),
                                                 ("factor", "碳酸盐排放因子", "tCO₂/t"), ("decomposed", "分解比例", "%"),
                                                 ("carbon", "含碳量", "%")):
                        if field in row:
                            values.append((label, caption, row[field], unit))
                    line = lines[key, row["id"]]
                    if key == "carbon_oxidation":
                        equations.append(f"{label}：{row['mass']} × {row['carbon']}/100 × 44/12 = {line['amount']} tCO₂。")
        values.extend(external_rows({"process"}, len(columns)))
        tables.append(_table(f"energy-b{process_number}", f"表 B.{process_number}　过程排放活动数据及排放因子",
                             columns, values or [("本期无该项活动", *("—",) * (len(columns) - 1))], footnotes=tuple(equations)))
    first_energy = len(tables) + 1
    for kind, number, title, unit in (("power", first_energy, "电力", "MWh"), ("heat", first_energy + 1, "热力", "GJ")):
        values = []
        notes = []
        for suffix, direction in (("in", "购入"), ("out", "输出")):
            key = f"{kind}_{suffix}"
            if key not in adopted:
                continue
            for row in adopted[key]:
                value = row.get("amount")
                values.append((direction, row.get("label") or direction, value if value not in ("", None) else "见折热明细",
                               row.get("factor", "见采用因子")))
                if value not in (None, "") and row.get("factor") not in (None, ""):
                    line = next((l for l in trace["lines"] if l.get("source_id") == row.get("id")
                                 and l.get("component") == key), None)
                    if line:
                        sign = "−" if suffix == "out" else ""
                        notes.append(f"{row.get('label') or direction}：{sign}({value} × {row['factor']}) = {line['amount']} {line['unit']}。")
        values.extend(external_rows({f"{kind}_in", f"{kind}_out"}, 4))
        if gypsum and kind == "heat":
            notes.append("原表 B.4 将数量列标为电量（MW·h）。本表按正文购入热力口径列热量（GJ）及同基准因子（tCO₂/GJ）。")
        tables.append(_table(f"energy-b{number}", f"表 B.{number}　{title}活动数据及排放因子",
                             ("方向", "明细", f"{'电量' if kind == 'power' else '热量'}（{unit}）", f"排放因子（tCO₂/{unit}）"),
                             values or [("本期无该项活动", "—", "—", "—")], footnotes=tuple(notes)))
    return (ReportSection("energy-annex", "附录 B　排放汇总及活动明细", tuple(tables)),)

def ceramic_annex(record, raw, trace):
    """GB/T 32151.52—2025, B.1 and B.2. Preserve each material analysis."""
    data = raw.get("adopted_input", {})
    if not data.get("scope_confirmed") or "tables" not in data:
        return ()
    tables = data["tables"]
    categories = {"fuel": "化石燃料燃烧", "process": "过程排放", "power_in": "购入电力", "heat_in": "购入热力"}
    totals = [("企业合计", str(record.calculation_result.total_amount))]
    for key, label in categories.items():
        groups = {line["group"] for line in trace["lines"] if line.get("component") == key}
        if len(groups) > 1 or not groups.issubset(trace["subtotals"]):
            return ()
        totals.append((label, trace["subtotals"][next(iter(groups))] if groups else "0"))
    activities, steps = [], []
    amounts = {(line.get("source_key"), line.get("source_id")): line for line in trace["lines"]}
    for key, category, unit in (("fuel_heat", "fuel", "GJ"), ("kiln_carbonate", "process", "t"),
                                ("power_in", "power_in", "MWh"), ("heat_in", "heat_in", "GJ")):
        for row in tables.get(key, ()):
            label = row.get("label") or categories[category]
            if key == "kiln_carbonate":
                activities.extend(((label, "入窑坯体及装饰材料总质量", row["mass"], "t"),
                                   (label, "碳酸根含量（质量分数）", row["carbonate"], "%")))
                expression = f"{row['mass']} × {row['carbonate']}/100 × 44/60"
            else:
                parameter = "燃料折热量（净消耗量及热值见底表）" if key == "fuel_heat" else categories[category] + "量"
                activities.append((label, parameter, row["amount"], unit))
                expression = f"{row['amount']} × {row['factor']}"
            if line := amounts.get((key, row.get("id"))):
                steps.append(f"{label}（{line['clause']}）：{expression} = {line['amount']} {line['unit']}。")
        external = [r for r in tables.get("verified_components", ()) if r.get(category) not in ("", None)]
        for row in external:
            activities.append((categories[category], row.get("label") or "原始活动资料见外部计算底表", "—", "—"))
        if not external and not tables.get(key):
            activities.append((categories[category], "本期无该项活动", "—", "—"))
    return (ReportSection("ceramic-annex", "附录 B　日用陶瓷企业报告数据", (
        _table("ceramic-b1", "表 B.1　报告主体年度温室气体排放量汇总表", ("排放源类别", "总计（tCO₂）"), totals),
        _table("ceramic-b2", "表 B.2　报告主体活动水平数据一览表", ("排放源", "参数名称", "数据值", "计量单位"), activities),
    ), tuple(steps)),)

def aluminium_annex(record, raw, trace, layout):
    adopted = raw.get("adopted_input", {}).get("tables", {})
    originals = raw.get("tables", {})
    lines = {(line.get("source_key"), line.get("source_id")): line for line in trace["lines"]}
    fuel, activities, factors, electricity, heat = [], [], [], [], []
    activity_fields = {"aluminium_t", "quantity", "aem", "raw_t", "good_t", "offspec_t", "dust_t",
                       "green_t", "baked_t", "tar_t", "packing_t", "residue_t"}
    process_names = {"carbonate": "碳酸盐分解", "urea": "尿素脱硝", "anode_calcination": "预焙阳极煅烧",
                     "electrolysis_slope": "电解铝", "electrolysis_measured": "电解铝",
                     "baking_components": "预焙阳极焙烧", "baking_balance": "预焙阳极焙烧"}
    for key, group, fields in layout["tables"]:
        for index, row in enumerate(adopted.get(key, ())):
            source = originals[key][index]
            label = row.get("label") or f"{group}第 {index + 1} 行"
            if key in ("fuel_solid", "fuel_gas"):
                unit = "t" if key == "fuel_solid" else "万Nm³"
                fuel.append((label, f"{row['quantity']} {unit}", row["ncv"], row.get("source_note") or "见活动数据凭证",
                             row["carbon_per_gj"], row["oxidation_pct"], source.get("oxidation_pct_factor_basis") or "见因子来源"))
            elif key in ("bought_power", "sold_power", "bought_heat", "sold_heat"):
                target = electricity if "power" in key else heat
                direction = "购入" if key.startswith("bought") else "输出"
                line = lines.get((key, row.get("id")))
                target.append((direction, row.get("power_category") or label, row["quantity"], row["factor"],
                               line["amount"] if line else "原记录未保存该分项"))
            elif key in process_names:
                for field, name, unit in fields:
                    value = row.get(field)
                    if value in ("", None) or not unit:
                        continue
                    target = activities if field in activity_fields else factors
                    target.append((process_names[key], label, name, value, unit))
                if "anode_per_t" in row and "aluminium_t" in row:
                    from decimal import Decimal, localcontext
                    from packages.standards.industry_formula import POLICY
                    with localcontext(POLICY.context()):
                        net = Decimal(row["aluminium_t"]) * Decimal(row["anode_per_t"])
                    activities.append(("电解铝", label, "预焙阳极净耗", str(net), "t"))
    def rows_or_absent(rows, width):
        return rows or [("本期无该项活动", *("—",) * (width - 1))]
    process_columns = ("工序或排放过程", "活动", "参数名称", "量值", "单位")
    tables = (aluminium_summary(record, trace),
              _table("aluminium-b2", "表 B.2　化石燃料燃烧活动数据和排放因子", ("燃料品种", "消费量", "低位发热量（GJ/计量单位）",
                     "热值来源", "单位热值含碳量（tC/GJ）", "碳氧化率（%）", "氧化率来源"), rows_or_absent(fuel, 7)),
              _table("aluminium-b3", "表 B.3　过程排放活动数据", process_columns, rows_or_absent(activities, 5)),
              _table("aluminium-b4", "表 B.4　过程排放因子相关数据", process_columns, rows_or_absent(factors, 5)),
              _table("aluminium-b5", "表 B.5　购入和输出电力活动数据及排放因子", ("项目", "电力类别或来源", "电量（MWh）", "排放因子（tCO₂/MWh）", "排放量（tCO₂）"), rows_or_absent(electricity, 5)),
              _table("aluminium-b6", "表 B.6　购入和输出热力活动数据及排放因子", ("项目", "热力来源", "热量（GJ）", "排放因子（tCO₂/GJ）", "排放量（tCO₂）"), rows_or_absent(heat, 5)))
    return ReportSection("aluminium-annex", "附录 B　铝冶炼企业报告数据", tables)
