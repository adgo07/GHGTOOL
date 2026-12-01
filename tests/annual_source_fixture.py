"""Sources for existing synthetic annual calculation fixtures."""

import json
from copy import deepcopy
from decimal import Decimal
from unittest.mock import patch

from packages.standards.industry_electricity_scope import (
    DIRECT_NONFOSSIL_POWER, GEOGRAPHIC_POWER, LEGACY_MARKET, MARKET_POWER, MARKET_SCOPE, PROOF_COLUMN, RESIDUAL_ONLY,
    RESIDUAL_POWER, RESIDUAL_SUBJECT, SCOPE_COLUMN, SULFURIC_ACID, SULFURIC_ACID_ZERO_POWER,
    scope_form_fields,
)
from packages.standards.industry_factor_policy import (
    ELECTRIC_UNITS, GRID, GRID_LOSS_SUBJECT, _applies, _direction, _is_heat_table,
    _modes, factor_columns,
)
from packages.standards.national_default_factors import _load_asset


def reviewed_test_input(sid, original, spec):
    """Give synthetic examples internally traceable sources in an isolated registry."""
    case = deepcopy(original)
    case["tables"] = {table: [dict(row) for row in rows] for table, rows in case["tables"].items()}
    purchased_power = MARKET_SCOPE.get(sid, (None,))[0]
    market_rows = [row for row in case["tables"].get(purchased_power, ()) if row.get("power_category") in LEGACY_MARKET]
    for row in market_rows:
        row[SCOPE_COLUMN[0]] = MARKET_POWER
        row[PROOF_COLUMN[0]] = "合成合同｜合成结算凭证｜合成绿证"
    for row in case["tables"].get(purchased_power, ()):
        if row.get("power_category") == DIRECT_NONFOSSIL_POWER:
            row[PROOF_COLUMN[0]] = "合成月度电量记录｜合成绿证"
    if sid == SULFURIC_ACID:
        for row in case["tables"].get("power_in", ()):
            if row.get("power_category") in SULFURIC_ACID_ZERO_POWER:
                row[PROOF_COLUMN[0]] = "合成电量原始凭据"
    if sid == "gbt_32151_14_2023" and "oxalic_purity" in case["tables"] and case.get("expected") == "1.8":
        case["tables"]["oxalic_purity"][0]["factor"] = "0.698"
        case["expected"] = "3.141"  # 5 t × 90% × the standard's 0.698 tCO₂/t.
    entries, bindings = [], {}
    year = case["header"]["year"]
    form_tables = {"header": [case["header"]], **case["tables"]}
    for table, rows in form_tables.items():
        fields = spec["headers"] if table == "header" else spec["tables"][table][1]
        for index, row in enumerate(rows, 1):
            for field, _, unit in factor_columns(sid, table, fields):
                category = row.get("power_category")
                explicit_zero = (table == purchased_power and (category == DIRECT_NONFOSSIL_POWER or category in LEGACY_MARKET)
                                 or sid == SULFURIC_ACID and table == "power_in" and category in SULFURIC_ACID_ZERO_POWER)
                if not _applies(sid, table, field, row) or field == "factor" and explicit_zero:
                    continue
                if field not in row or row[field] == "":
                    continue
                basis = field + "_factor_basis"
                modes = _modes(sid, table, field, unit, row)
                reference = f"仅用于集成测试的合成证据 {sid}/{table}/{index}/{field}"
                supported_manual = next((m for m in ("实测", "供热方", "自备电厂", "核算报告") if m in modes), None)
                if supported_manual:
                    if supported_manual == "核算报告":
                        row[basis] = f"核算报告：{reference}｜第 {index} 行分项｜合成检测记录及因子计算明细"
                    else:
                        row[basis] = f"{supported_manual}：{reference}"
                    continue
                verification_id = f"test.annual.{table}.{index}.{field}"
                region = direction = None
                if sid == GRID and (table, field) == ("header", "electricity_factor"):
                    if row.get("province") != "宁夏":
                        raise ValueError("合成电网线损夹具只适用于宁夏所在的西北区域。")
                    subject, region, unit = GRID_LOSS_SUBJECT, "西北", "tCO₂/MWh"
                    row["factor_region"] = region
                    row[basis] = f"国家库：{verification_id}"
                elif unit in ELECTRIC_UNITS:
                    subject = "electricity"
                    if any(key == SCOPE_COLUMN[0] for key, _, _ in scope_form_fields(sid, table)):
                        use_residual = sid in RESIDUAL_ONLY or (market_rows and table == purchased_power)
                        row[SCOPE_COLUMN[0]] = RESIDUAL_POWER if use_residual else GEOGRAPHIC_POWER
                        if use_residual:
                            subject = RESIDUAL_SUBJECT
                    region = row.get("region") or f"合成测试区域{index}"
                    row["region" if "region" in row else "factor_region"] = region
                    direction = None if table == "header" else _direction(table, row)
                    row[basis] = f"国家库：{verification_id}"
                elif _is_heat_table(table):
                    subject = "heat"
                    direction = _direction(table, row)
                    row[basis] = f"国家库：{verification_id}"
                else:
                    subject = f"合成测试对象 {index}·{field}"
                    row[basis] = f"国家库：{subject}"
                value = str(row[field])
                binding_key = table, field, subject, region, direction
                if existing := bindings.get(binding_key):
                    if Decimal(existing["value"]) != Decimal(value) or existing["unit"] != unit:
                        raise ValueError(f"同一合成适用范围出现不同因子：{binding_key}")
                    row[basis] = f"国家库：{existing['verification_id']}"
                    continue
                entries.append({
                    "verification_id": verification_id, "factor_id": f"factor.{verification_id}",
                    "value": value, "unit": unit, "factor_year": int(year), "source_id": "source.test.annual",
                    "source_version": "test.synthetic", "source_url": "https://example.com/test-only",
                    "source_location": reference, "applicability": "仅用于集成测试",
                })
                bindings[binding_key] = {
                    "verification_id": verification_id, "standard_id": sid, "role": f"{table}.{field}",
                    "subject_id": subject, "region": region, "direction": direction,
                    "valid_from": f"{year}-01-01", "valid_to": f"{year}-12-31",
                    "value": value, "unit": unit, "applicability_evidence": reference,
                }
    return case, _load_asset(json.dumps({
        "asset_version": "test.synthetic", "entries": entries, "bindings": list(bindings.values()),
    }, ensure_ascii=False))


def isolated_source_bindings(bindings):
    return patch("packages.standards.national_default_factors._bindings", return_value=bindings)
