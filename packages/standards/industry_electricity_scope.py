"""Qualify annual electricity roles whose standards distinguish accounting methods."""

from decimal import Decimal

from .industry_input_values import _decimal_input, _text


GEOGRAPHIC_POWER = "地理平均网电"
RESIDUAL_POWER = "市场剩余网电"
MARKET_POWER = "已结算的市场化非化石购电"
DIRECT_NONFOSSIL_POWER = "未并网非化石直供"
NATIONAL_FALLBACK_POWER = "区域无适用值，采用全国平均"
RESIDUAL_SUBJECT = "electricity.market_residual"
NATIONAL_FALLBACK_SUBJECT = "electricity.national_fallback"
SCOPE_COLUMN = ("power_accounting_scope", "电力核算口径（按实际电量分行）", "")
PROOF_COLUMN = ("power_scope_evidence", "非化石购电证明编号（市场合同｜结算凭证｜绿证；直供填证明）", "")
SUPPLY_PROOF_COLUMN = ("power_supply_proof", "供电单位无适用实测值的依据（采用国家库时填写）", "")
FALLBACK_PROOF_COLUMN = ("power_fallback_proof", "区域无适用值时的实际旧电网区域及依据（旧六区名｜依据）", "")
SCOPE_CHOICES = (GEOGRAPHIC_POWER, RESIDUAL_POWER, MARKET_POWER, DIRECT_NONFOSSIL_POWER)
SCOPE_COLUMNS = frozenset(field[0] for field in (SCOPE_COLUMN, PROOF_COLUMN, SUPPLY_PROOF_COLUMN, FALLBACK_PROOF_COLUMN))

# Only editions with an expressly defined market/ordinary split are exposed.
MARKET_SCOPE = {
    "gbt_32151_4_2026": ("bought_power", "sold_power", "附录 D"),
    "gbt_32151_5_2026": ("bought_power", "sold_power", "附录 B"),
    "gbt_32151_11_2026": ("power_in", "power_out", "附录 D"),
    "gbt_32151_20_2024": ("bought_power", None, "附录 D"),
    "gbt_32151_31_2024": ("power_in", "power_out", "4.1"),
    "gbt_32151_32_2024": ("power_in", "power_out", "第 4 章"),
    "gbt_32151_35_2025": ("power_in", "power_out", "附录 E"),
    "gbt_32151_36_2024": ("power_in", "power_out", "附录 E"),
    "gbt_32151_37_2024": ("power_in", "power_out", "附录 F"),
    "gbt_32151_38_2024": ("power_in", "power_out", "附录 E"),
    "gbt_32151_39_2025": ("power_in", None, "附录 D"),
    "gbt_32151_40_2025": ("power_in", "power_out", "附录 E"),
    "gbt_32151_41_2024": ("bought_power", None, "5.2.4.3"),
    "gbt_32151_42_2024": ("power_in", "power_out", "附录 D"),
    "gbt_32151_43_2024": ("power_in", "power_out", "附录 D"),
    "gbt_32151_44_2024": ("power_in", "power_out", "附录 D"),
    "gbt_32151_47_2024": ("power_in", "power_out", "附录 D"),
    "gbt_32151_48_2026": ("power_in", "power_out", "非化石能源电力附录"),
    "gbt_32151_49_2026": ("power_in", "power_out", "附录 D"),
    "gbt_32151_50_2025": ("power_in", "power_out", "附录 E"),
    "gbt_32151_51_2025": ("power_in", None, "附录 D"),
}
DIRECT_SUPPLY = frozenset({"gbt_32151_4_2026", "gbt_32151_5_2026", "gbt_32151_48_2026",
                           "gbt_32151_49_2026", "gbt_32151_50_2025", "gbt_32151_51_2025"})
RESIDUAL_ONLY = frozenset({"gbt_32151_35_2025", "gbt_32151_36_2024", "gbt_32151_37_2024",
                           "gbt_32151_38_2024", "gbt_32151_39_2025", "gbt_32151_40_2025"})
GEOGRAPHIC_ONLY = {"gbt_32151_31_2024", "gbt_32151_32_2024"}
PREFER_MEASUREMENT = "gbt_32151_11_2026"
REGION_FIRST = "gbt_32151_20_2024"
LEGACY_MARKET = {"已执行结算的市场化非化石电", "符合条件的市场化非化石购电"}
MARKET_TWO_PROOFS = {
    "gbt_32151_4_2026": "合同｜交易结算凭证",
    "gbt_32151_42_2024": "合同｜交易结算凭证或绿证",
}
SULFURIC_ACID = "gbt_32151_54_2025"
SULFURIC_ACID_ZERO_POWER = {"外购绿电", "购入电量采用适用绿证", "购入的余热发电量"}


def scope_form_fields(standard, table):
    if (standard, table) == (SULFURIC_ACID, "power_in"):
        return ((PROOF_COLUMN[0], "零因子购电的电量来源或对应凭据编号", ""),)
    rule = MARKET_SCOPE.get(standard)
    if rule is None or table not in rule[:2]:
        return ()
    fields = (SCOPE_COLUMN,)
    if table == rule[0] and standard not in GEOGRAPHIC_ONLY:
        if market_proof := MARKET_TWO_PROOFS.get(standard):
            help_text = f"市场填{market_proof}"
            if standard in DIRECT_SUPPLY:
                help_text += "；直供填月度电量统计原始记录"
            fields += ((PROOF_COLUMN[0], f"非化石购电证明编号（{help_text}）", ""),)
        elif standard == "gbt_32151_51_2025":
            fields += ((PROOF_COLUMN[0], "非化石购电证明编号（市场填合同｜结算凭证｜绿证；直供填月度记录｜绿证）", ""),)
        else:
            fields += (PROOF_COLUMN,)
    if standard == PREFER_MEASUREMENT:
        fields += (SUPPLY_PROOF_COLUMN,)
    if standard == REGION_FIRST:
        fields += (FALLBACK_PROOF_COLUMN,)
    return fields


def _source_is_national(row):
    basis = row.get("factor_factor_basis") or row.get("source_note") or ""
    return str(basis).partition("：")[0].partition(":")[0].strip() == "国家库"


def validate_power_scope(standard, tables, *, market_purchase):
    """Ensure that any selected market residual measures remaining purchase only."""
    rule = MARKET_SCOPE.get(standard)
    if rule is None:
        return
    purchase, export, _ = rule
    purchases = tables.get(purchase, ())
    exports = tables.get(export, ())
    geographic_omission = market_purchase
    if standard in GEOGRAPHIC_ONLY:
        geographic_omission |= any(not all(value in (None, "", 0, "0") for value in item.values())
                                  for item in tables.get("disclosure_green_power", ()))
    scope_for_export = RESIDUAL_POWER if standard in RESIDUAL_ONLY else GEOGRAPHIC_POWER
    allowed = (*SCOPE_CHOICES, NATIONAL_FALLBACK_POWER) if standard == REGION_FIRST else SCOPE_CHOICES
    for table, rows in ((purchase, purchases), (export, exports)):
        for row in rows:
            scope = _text(row.get(SCOPE_COLUMN[0]), "电力核算口径")
            if scope and (scope not in allowed or table == export and scope != scope_for_export):
                raise ValueError("请按购入或输出的实际活动选择适用的电力核算口径。")
            if not _source_is_national(row):
                continue
            if not scope:
                raise ValueError("选用国家库前请填写电力核算口径；按实际购入和输出分别填报。")
            if standard == PREFER_MEASUREMENT:
                _text(row.get(SUPPLY_PROOF_COLUMN[0]), SUPPLY_PROOF_COLUMN[1], required=True)
            if scope == NATIONAL_FALLBACK_POWER:
                proof = _text(row.get(FALLBACK_PROOF_COLUMN[0]), FALLBACK_PROOF_COLUMN[1], required=True)
                region, _, explanation = proof.replace("｜", "|").partition("|")
                if region.strip() != "华中" or not explanation.strip():
                    raise ValueError("全国兜底须对应本批未有同边界值的旧华中，并填写实际生产所在地及依据。")
            if scope == RESIDUAL_POWER and not market_purchase and standard not in RESIDUAL_ONLY:
                raise ValueError("采用市场剩余网电因子前，须分行填报已结算的市场化非化石购入量及证明。")
            if table == purchase and scope in (GEOGRAPHIC_POWER, NATIONAL_FALLBACK_POWER) and geographic_omission:
                raise ValueError("已申报市场化非化石购电。剩余购入电量请采用市场剩余网电口径。")


def qualified_zero_inputs(standard, tables):
    """Validate the supporting documents and identify the exact purchase rows using zero."""
    rule = MARKET_SCOPE.get(standard)
    if standard == SULFURIC_ACID:
        purchase, clause = "power_in", "6.2.5 式（5）、8.4.1"
    elif rule is None or standard in GEOGRAPHIC_ONLY:
        return {}, False
    else:
        purchase, _, clause = rule
    zero_rows = {}
    has_market_purchase = False
    for index, row in enumerate(tables.get(purchase, ()), 1):
        category = row.get("power_category")
        if standard == SULFURIC_ACID and category not in SULFURIC_ACID_ZERO_POWER:
            continue
        scope = _text(row.get(SCOPE_COLUMN[0]), SCOPE_COLUMN[1])
        legacy_scope = None
        if category in LEGACY_MARKET:
            legacy_scope = MARKET_POWER
        elif category == DIRECT_NONFOSSIL_POWER or (standard == SULFURIC_ACID and category in SULFURIC_ACID_ZERO_POWER):
            legacy_scope = category
        if scope and legacy_scope and scope != legacy_scope:
            raise ValueError("购电属性与本行电力核算口径不一致，请核对实际购入的电力类型。")
        scope = scope or legacy_scope
        if scope not in (MARKET_POWER, DIRECT_NONFOSSIL_POWER) and not (
            standard == SULFURIC_ACID and scope in SULFURIC_ACID_ZERO_POWER
        ):
            continue
        if category and legacy_scope != scope:
            raise ValueError("购电属性与本行电力核算口径不一致，请核对实际购入的电力类型。")
        if scope == DIRECT_NONFOSSIL_POWER and standard not in DIRECT_SUPPLY:
            raise ValueError("本版非化石电力附录未规定本类购入电量按直供零因子采用。")
        proof_label = "零因子购电的电量来源或对应凭据编号" if standard == SULFURIC_ACID else "非化石购电证明编号"
        proof = _text(row.get(PROOF_COLUMN[0]), proof_label, required=True)
        if scope == MARKET_POWER:
            references = [item.strip() for item in proof.replace("｜", "|").split("|")]
            expected_counts = {2, 3} if standard in MARKET_TWO_PROOFS else {3}
            if len(references) not in expected_counts or not all(references):
                format_hint = MARKET_TWO_PROOFS.get(standard, "合同｜交易结算凭证｜绿证")
                raise ValueError(f"市场化非化石购电请填写对应证明编号（{format_hint}）。")
            amount = row.get("amount") or row.get("quantity")
            has_market_purchase |= amount not in (None, "") and _decimal_input(amount, f"购电第 {index} 行的电量") > Decimal(0)
        if scope == DIRECT_NONFOSSIL_POWER and standard == "gbt_32151_51_2025":
            references = [item.strip() for item in proof.replace("｜", "|").split("|")]
            if len(references) != 2 or not all(references):
                raise ValueError("本版未并网非化石直供请填写月度电量统计原始记录和绿证编号（记录｜绿证）。")
        if row.get("factor") not in (None, "") and _decimal_input(row["factor"], f"购电第 {index} 行的排放因子") != Decimal(0):
            raise ValueError("已核实的非化石购电应采用公式规定的零因子，请核对录入值。")
        if _source_is_national(row):
            raise ValueError("符合条件的非化石购电由本版规则取零，请清空该行的国家库取值依据。")
        zero_rows[purchase, index] = (scope, proof, clause)
    return zero_rows, has_market_purchase
