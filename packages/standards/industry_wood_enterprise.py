"""GB/T 32151.31—2024 annual green electricity accounting and disclosures."""
from collections import defaultdict
from decimal import Decimal, localcontext

from .industry_additive_enterprise import AdditiveEnterprise, UNIT_COLUMN, unit_of
from .industry_enterprise_rows import META_COLUMNS, NOTE_COLUMN, Table
from .industry_formula import Field, POLICY
from .industry_input_values import _text


WOOD_ID = "gbt_32151_31_2024"
GREEN_PURCHASE = "wood_green_purchase"
GREEN_PRODUCTION = "wood_green_production"
GREEN_DEDUCTION = "wood_green_electricity_deduction"
DEDUCTION_LABEL = "外购使用绿电对应排放扣减"
DEDUCTION_CLAUSE = "4.1.2、6.2.4.1.1 式（9）"
DISCLOSURE_CLAUSE = "4.3、8.6"

AMOUNT = Field("amount", "实际使用的外购绿色电量", "MWh")
GENERATED = Field("generated", "绿色电力发电量", "MWh")
OWN_USE = Field("own_use", "其中自发自用量（无则填 0）", "MWh")
EXPORTED = Field("exported", "其中外送量（无则填 0）", "MWh")


class WoodEnterprise(AdditiveEnterprise):
    def __init__(self, title, formulas, postings, **options):
        super().__init__(WOOD_ID, title, formulas, postings, **options)
        self.algorithm_version = WOOD_ID.upper().replace("_", "-") + "-ENTERPRISE-3"
        green_tables = {
            GREEN_PURCHASE: Table("外购绿电使用与扣减", (
                ("purchase_id", "对应购入电力明细编号", ""),
                (AMOUNT.key, AMOUNT.label, AMOUNT.unit),
                ("included_in_gross", "对应购入电量完整包含该绿电，且未预先扣减", ""),
            )),
            GREEN_PRODUCTION: Table("绿色电力生产及去向", (
                (GENERATED.key, GENERATED.label, GENERATED.unit),
                (OWN_USE.key, OWN_USE.label, OWN_USE.unit),
                (EXPORTED.key, EXPORTED.label, EXPORTED.unit),
                ("export_id", "对应输出电力明细编号（有外送时填）", ""),
                UNIT_COLUMN,
            )),
        }
        self.tables.update(green_tables)
        self.FORM_SPEC["tables"].update({
            key: (table.title, META_COLUMNS + table.fields + NOTE_COLUMN)
            for key, table in green_tables.items()
        })
        self.FORM_SPEC["legacy_omitted_tables"] = tuple(green_tables)
        self.FORM_SPEC["field_choices"]["included_in_gross"] = ("是", "否")

    def _apply_industry_adjustments(self, ctx):
        boundaries = {row["label"]: row for row in ctx.secondary_results}
        purchases = {row["id"]: row for row in ctx.tables["power_in"]}
        purchase_rule = self.rules["power_in"]
        claimed_purchases = set()
        co2_parameters = set()
        deductions = defaultdict(Decimal)

        for row in ctx.tables[GREEN_PURCHASE]:
            location = ctx.row_locations[row["id"]]
            purchase_id = _text(row.get("purchase_id"), "对应购入电力明细编号", required=True)
            if purchase_id not in purchases:
                raise ValueError(f"{location}：请关联同一核算年度已按式（9）计入的购电明细。")
            confirmation = row.get("included_in_gross")
            if confirmation is not True and confirmation != "是":
                raise ValueError(f"{location}：请确认购电毛额完整包含该绿电，且未预先扣减。")
            if purchase_id in claimed_purchases:
                raise ValueError(f"{location}：对应购电明细已用于扣减。同一购电明细请合并填报。")

            purchase = purchases[purchase_id]
            purchased_amount_field, factor_field = purchase_rule.fields
            purchased = purchased_amount_field.parse(purchase["amount"])
            factor = factor_field.parse(purchase["factor"])
            green = AMOUNT.parse(row.get("amount"))
            if green > purchased:
                raise ValueError(f"{location}：外购使用绿电量超过对应购电明细中已计入的电量。")

            claimed_purchases.add(purchase_id)
            unit = unit_of(purchase)
            amount = purchase_rule.calculate({"amount": green, "factor": factor})
            deduction = self._characterize_co2(ctx, row, purchase_rule.unit, amount, co2_parameters)
            deductions[unit] += deduction
            ctx.parameter(row, AMOUNT.key, AMOUNT.label, green, AMOUNT.unit,
                          location=DEDUCTION_CLAUSE, purchase_id=purchase_id)
            ctx.parameter(row, "linked_purchase_factor", "对应购入电力采用的排放因子", factor, factor_field.unit,
                          source=purchase.get("source_note", ""), location=DEDUCTION_CLAUSE, purchase_id=purchase_id)
            label = f"{unit} · {DEDUCTION_LABEL}" if unit else DEDUCTION_LABEL
            ctx.emit(row, DEDUCTION_LABEL, deduction, DEDUCTION_CLAUSE, deduct=True, label=label, gas_id="CO2e")
            ctx.lines[-1].update(component=GREEN_DEDUCTION, accounting_unit=unit, purchase_id=purchase_id)
            self._disclose(ctx, row, unit, "外购使用绿电量", green, AMOUNT.unit, purchase_id=purchase_id)
            self._disclose(ctx, row, unit, DEDUCTION_LABEL, deduction, self.unit,
                           clause=DEDUCTION_CLAUSE, purchase_id=purchase_id)

        for unit, deduction in deductions.items():
            boundary = boundaries[unit or "企业"]
            boundary["amount"] = str(Decimal(boundary["amount"]) - deduction)
            boundary["components"][GREEN_DEDUCTION] = str(deduction)
            boundary["clause"] += "、4.1.2"

        self._disclose_production(ctx)

    def _disclose_production(self, ctx):
        outputs = {row["id"]: row for row in ctx.tables["power_out"]}
        reported_exports = set()
        export_amount_field = self.rules["power_out"].fields[0]
        for row in ctx.tables[GREEN_PRODUCTION]:
            location = ctx.row_locations[row["id"]]
            generated = GENERATED.parse(row.get(GENERATED.key))
            own_use = OWN_USE.parse(row.get(OWN_USE.key))
            exported = EXPORTED.parse(row.get(EXPORTED.key))
            unit = unit_of(row)
            export_id = _text(row.get("export_id"), "对应输出电力明细编号")
            if not _within_generation(generated, own_use, exported):
                raise ValueError(f"{location}：自发自用量与外送量之和超过绿色电力发电量。")
            if exported:
                if export_id not in outputs or export_id in reported_exports:
                    raise ValueError(f"{location}：绿电外送须关联一条本年度尚未用于绿电生产披露的输出电力明细。")
                output = outputs[export_id]
                output_unit = unit_of(output)
                if (unit and unit != output_unit) or exported > export_amount_field.parse(output["amount"]):
                    raise ValueError(f"{location}：绿电外送量或核算单元与对应输出电力明细不符。")
                unit = output_unit
                reported_exports.add(export_id)
            elif export_id:
                raise ValueError(f"{location}：请填报对应的绿电外送量，或清空输出电力明细编号。")
            self._disclose(ctx, row, unit, GENERATED.label, generated, GENERATED.unit)
            self._disclose(ctx, row, unit, "自发自用绿电量", own_use, OWN_USE.unit)
            self._disclose(ctx, row, unit, "绿色电力外送量", exported, EXPORTED.unit, export_id=export_id)

    @staticmethod
    def _disclose(ctx, row, unit, label, value, measure, *, clause=DISCLOSURE_CLAUSE, **links):
        name = ctx.row_labels[row["id"]] if row.get("label") else ""
        ctx.separate_information.append({
            "kind": "wood_green_power", "label": " · ".join(filter(None, (unit, name, label))),
            "value": str(value), "unit": measure, "clause": clause, "activity_id": row["id"],
            "accounting_unit": unit, "source": row.get("source_note", ""), **links,
        })

    def calculate_enterprise(self, payload):
        result = super().calculate_enterprise(payload)
        if payload["tables"].get(GREEN_PURCHASE):
            result["rule_ids"].append(GREEN_DEDUCTION)
        return result


def _within_generation(generated, own_use, exported):
    # Align the exact input decimals for the metered electricity balance comparison.
    if not own_use or not exported:
        return max(own_use, exported) <= generated
    inputs = (own_use, exported)
    highest = max(value.adjusted() for value in inputs)
    lowest = min(value.as_tuple().exponent for value in inputs)
    with localcontext(POLICY.context()) as context:
        context.prec = max(context.prec, highest - lowest + 2)
        return own_use + exported <= generated
