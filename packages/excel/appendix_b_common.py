"""Shared Appendix B workbook cell and parameter helpers."""
from __future__ import annotations

import re
from decimal import Decimal
from hashlib import sha256

from packages.core.models import ValueType
from packages.standards.carbon_material import ParameterSourceKind, ParameterValue
from packages.standards.carbon_material_input_policy import (
    STANDARD_DEFAULT,
    CALCULATED,
    MEASURED,
    validate_parameter_source_policy,
)

from .ingress import ImportMessage


_APPENDIX_TABLE_WIDTHS = {
    "B.2": 10,
    "B.3": 5,
    "B.4": 5,
    "B.5": 5,
    "B.6": 7,
    "B.7": 7,
    "B.8": 5,
    "B.9": 7,
}


def _stable_id(prefix: str, *parts: object) -> str:
    raw = "|".join(str(part) for part in parts).encode("utf-8")
    return f"{prefix}-{sha256(raw).hexdigest()[:20]}"


def _has_value(cell) -> bool:
    return cell.value is not None and cell.value != ""


def _is_appendix_footer_row(worksheet, row: int) -> bool:
    """Recognize only marked footer rows whose merges span the whole table.

    Activity labels are user-editable in several Appendix B tables. Prefix-only
    checks can therefore mistake valid names such as "A Sample Batch" or a
    fuel beginning with "使用提示" for a footer and silently discard activity.
    The approved master marks footer rows with a full-width merge; preserve that
    structure and require one of its known footnote/prompt markers as evidence.
    """
    value = worksheet[f"A{row}"].value
    if not isinstance(value, str):
        return False
    table_width = _APPENDIX_TABLE_WIDTHS.get(worksheet.title)
    if table_width is None:
        return False

    spans = sorted(
        (area.min_col, area.max_col)
        for area in worksheet.merged_cells.ranges
        if area.min_row == row and area.max_row == row
    )
    covered_through = 0
    for first, last in spans:
        if first > covered_through + 1:
            break
        covered_through = max(covered_through, last)
        if covered_through >= table_width:
            break
    if covered_through < table_width:
        return False

    text = value.strip()
    if text.startswith(("使用提示：", "数据提示：", "备注：", "数据来源：")):
        return True
    if text == "排放量（tCO₂）" or text.startswith("排放量自动计算并只读"):
        return True
    return re.match(r"^[ab]\s{2,}(?:若|对于|填写|报告主体|脱硫剂名称)", text) is not None


def _factor_value(factor):
    if factor is None:
        return None
    normalized = getattr(factor, "normalized_value", None)
    return normalized if normalized is not None else getattr(factor, "value", None)


def _domain_factor_unit(factor) -> str:
    unit = getattr(factor, "normalized_unit", None) or factor.unit
    return {
        "tCO₂/MWh": "tCO2/MWh",
        "tCO₂/GJ": "tCO2/GJ",
        "tCO₂/t": "tCO2/t",
    }.get(unit, unit)


def _parameter_value(factor, reason: str, *, unit: str | None = None,
                     source_version: str | None = None) -> ParameterValue:
    kinds = {
        ValueType.STANDARD_DEFAULT: ParameterSourceKind.STANDARD_DEFAULT,
        ValueType.STANDARD_SPECIFIED: ParameterSourceKind.STANDARD_SPECIFIED,
        ValueType.GOVERNMENT_PUBLISHED: ParameterSourceKind.OFFICIAL_PUBLISHED,
        ValueType.MEASURED: ParameterSourceKind.MEASURED,
        ValueType.DERIVED: ParameterSourceKind.CALCULATED,
        ValueType.SYSTEM_CONSTANT: ParameterSourceKind.CALCULATED,
        ValueType.SCIENTIFIC_REFERENCE: ParameterSourceKind.USER_DEFINED,
        ValueType.HISTORICAL: ParameterSourceKind.USER_DEFINED,
    }
    factor_year = getattr(factor, "factor_year", None)
    if source_version is None:
        source_version = getattr(factor, "source_version", None)
        if source_version is None:
            candidate = getattr(factor, "version", None)
            # The Catalog-to-Resolver bridge currently places factor_year in
            # Factor.version. Preserve it as factor_year, not as a source edition.
            if candidate is not None and str(candidate) != str(factor_year):
                source_version = candidate
    parameter_unit = unit or _domain_factor_unit(factor)
    return ParameterValue(
        factor.parameter_id, _factor_value(factor), parameter_unit, kinds[factor.value_type],
        factor.source_id, source_version, factor.source_location, reason,
        factor.factor_id, factor_year,
    )


def _user_parameter(value: Decimal, parameter_id: str, unit: str, location: str,
                    source_kind: ParameterSourceKind = ParameterSourceKind.USER_DEFINED,
                    *, selection_reason: str | None = None) -> ParameterValue:
    return ParameterValue(
        parameter_id=parameter_id, value=value, unit=unit, source_kind=source_kind,
        source_id=None, source_version=None, source_location=location,
        selection_reason=selection_reason or "工作簿提供未核验来源；本次按用户提供值进入现有计算链。",
    )


_SOURCE_LABEL_KINDS = {"缺省值": STANDARD_DEFAULT, "计算值": CALCULATED, "实测值": MEASURED}


def _validate_source_choice(field_id, source_label, *, origin, has_resolver_binding,
                            errors, location, field_label, carbonate_component_count=1, resolved_context=None):
    source_kind = _SOURCE_LABEL_KINDS.get(source_label)
    if source_kind is None:
        return False
    issue = validate_parameter_source_policy(
        field_id, source_kind, origin=origin,
        has_resolver_binding=has_resolver_binding,
        carbonate_component_count=carbonate_component_count,
        resolved_context=resolved_context,
    )
    if issue is None:
        return True
    _, code, message = issue
    errors.append(ImportMessage(code, message, location, field_label))
    return False


def _warn_missing_source(warnings, location, label):
    warnings.append(ImportMessage("EXB01_SOURCE_REFERENCE_MISSING", "工作簿未提供外部来源说明；此提醒不阻断预览或计算。", location, label))


def _adopt_exact_default(value, factor, adopt_factor, reason, errors, mismatch, *, valid_cell=True):
    if factor is None or (value is not None and value != _factor_value(factor)):
        errors.append(mismatch)
        return None
    if not valid_cell:
        return None
    return adopt_factor(factor, reason)


def _adopt_user_parameter(value, parameter_id, unit, location, source_kind, warnings, label,
                          *, selection_reason=None):
    parameter = (
        _user_parameter(value, parameter_id, unit, location, source_kind, selection_reason=selection_reason)
        if value is not None else None
    )
    _warn_missing_source(warnings, location, label)
    return parameter
