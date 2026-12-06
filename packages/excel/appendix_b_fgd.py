"""Table B.7 desulfurization workbook input."""
from __future__ import annotations

from decimal import Decimal

from packages.standards.carbon_material import (
    CarbonateComponent,
    FGDInput,
    InputValue,
    ParameterSourceKind,
    SOURCE_FGD,
)
from packages.standards.carbon_material_business_policy import resolve_fgd_field
from packages.standards.carbon_material_input_policy import (
    InputOrigin,
    STANDARD_DEFAULT,
    MEASURED,
    validate_parameter_source_policy,
    carbonate_c2_identity,
)

from .ingress import ImportMessage
from .templates import template_capabilities
from .appendix_b_common import (
    _SOURCE_LABEL_KINDS,
    _adopt_exact_default,
    _adopt_user_parameter,
    _has_value,
    _is_appendix_footer_row,
    _stable_id,
)


def parse_fgd(workbook, context, reader, errors, warnings, output, involved, unit_id, *, resolver, policy, adopt_factor, template_service, template_version="1.0.0"):
    ws = workbook["B.7"]
    current = template_capabilities(template_version).structured_processes
    stop = next((row for row in range(3, ws.max_row + 1)
                 if _is_appendix_footer_row(ws, row)), ws.max_row + 1)
    merge_rows: dict[int, list[object]] = {1: [], 2: []}
    for area in ws.merged_cells.ranges:
        if area.min_col in merge_rows and area.min_row >= 3 and area.max_row < stop:
            merge_rows[area.min_col].append(area)
    a_ranges = sorted(merge_rows[1], key=lambda item: item.min_row)
    b_ranges = sorted(merge_rows[2], key=lambda item: item.min_row)
    a_bounds = {(item.min_row, item.max_row): item for item in a_ranges}
    b_bounds = {(item.min_row, item.max_row): item for item in b_ranges}
    merged_rows = {
        row for item in (*a_ranges, *b_ranges)
        for row in range(item.min_row, item.max_row + 1)
    }
    groups: list[tuple[int, int, bool]] = []
    for bounds, a_range in a_bounds.items():
        if bounds in b_bounds:
            groups.append((bounds[0], bounds[1], True))
        else:
            errors.append(ImportMessage(
                "EXB01_FGD_BATCH_STRUCTURE_INVALID",
                "A 列批次名称与 B 列消耗量的合并范围必须一致。",
                f"B.7!A{a_range.min_row}", "碳酸盐批次名称",
            ))
    for bounds, b_range in b_bounds.items():
        if bounds not in a_bounds:
            errors.append(ImportMessage(
                "EXB01_FGD_BATCH_STRUCTURE_INVALID",
                "A 列批次名称与 B 列消耗量的合并范围必须一致。",
                f"B.7!B{b_range.min_row}", "批次消耗量",
            ))

    explicit_starts: list[int] = []
    for row in range(3, stop):
        if row in merged_rows:
            continue
        has_name = _has_value(ws[f"A{row}"])
        has_amount = _has_value(ws[f"B{row}"])
        if has_name and has_amount:
            explicit_starts.append(row)
        elif has_name:
            errors.append(ImportMessage(
                "EXB01_FGD_BATCH_BOUNDARY_INVALID",
                "新增批次边界必须在同一行明确填写批次名称和消耗量。",
                f"B.7!B{row}", "批次消耗量",
            ))
        elif has_amount:
            errors.append(ImportMessage(
                "EXB01_FGD_BATCH_BOUNDARY_INVALID",
                "新增批次边界必须在同一行明确填写批次名称和消耗量。",
                f"B.7!A{row}", "碳酸盐批次名称",
            ))

    all_starts = sorted([start for start, _, _ in groups] + explicit_starts)
    for start in explicit_starts:
        next_start = next((item for item in all_starts if item > start), stop)
        groups.append((start, next_start - 1, False))
    groups.sort(key=lambda item: item[0])
    # C/I labels are placeholders only while they still match controlled
    # template cells. Include the second empty group and its default I values;
    # changed identity cells are business input even without parameters.
    # The registered old templates share these cells; v1 has no I selector.
    static_identities = {
        row: (name, origin if current else None)
        for row, (name, origin) in enumerate(template_service.fgd_template_identities(), 3)
    }

    def identity_entered(row):
        actual = (ws[f"C{row}"].value, ws[f"I{row}"].value if current else None)
        if not any(value is not None and value != "" for value in actual):
            return False
        expected = static_identities.get(row, (None, "目录" if current else None))
        return actual != expected

    grouped_rows = {row for start, end, _ in groups for row in range(start, end + 1)}
    for row in range(3, stop):
        if row in grouped_rows:
            continue
        if identity_entered(row) or any(_has_value(ws[f"{col}{row}"]) for col in ("DEFHJKL" if template_capabilities(template_version).explicit_fgd_ratios else "DEFHJ" if current else "DEF")):
            errors.append(ImportMessage(
                "EXB01_FGD_BATCH_BOUNDARY_REQUIRED",
                "该碳酸盐组分数据没有落在明确的 A/B 批次合并组或新批次边界内。",
                f"B.7!C{row}", "碳酸盐组分",
            ))

    explicit_ratios = template_capabilities(template_version).explicit_fgd_ratios
    explicit_factor_source = template_capabilities(template_version).explicit_fuel_sources
    facilities = {}
    for ordinal, (start, end, _merged) in enumerate(groups, 1):
        batch_name = reader.text(workbook, "B.7", f"A{start}", errors, field_label="脱硫剂 / 批次名称")
        amount = reader.number(workbook, "B.7", f"B{start}", errors, field_label="本批整剂净耗量")
        active_columns = "DEFHJKL" if explicit_ratios else "DEFHJ"
        active_rows = [row for row in range(start, end + 1)
                       if identity_entered(row) or any(_has_value(ws[f"{col}{row}"]) for col in active_columns)]
        if amount is None and batch_name is None and not active_rows:
            continue
        if not batch_name or amount is None:
            errors.append(ImportMessage("EXB01_FGD_BATCH_AMOUNT_REQUIRED", "请完整填写本批次名称及整剂净耗量。", f"B.7!A{start}", "脱硫批次"))
            continue
        if not active_rows:
            errors.append(ImportMessage("EXB01_FGD_COMPONENT_REQUIRED", "本批次缺少碳酸盐组分输入。", f"B.7!C{start}", "碳酸盐组分"))
            continue
        facility_code = reader.text(workbook, "B.7", f"M{start}", errors, field_label="设施编号") if explicit_ratios else None
        # The immutable workbook unit identity namespaces opaque ingress IDs.
        # Coordinates locate the original group only during first parsing;
        # saved Canonical/Project identities are never regenerated from labels.
        instance_id = _stable_id("fgd", unit_id, ordinal, "batch")
        batch_id = _stable_id("fgd-batch", unit_id, ordinal, "batch")
        facility_id = facilities.setdefault(facility_code, _stable_id("fgd-facility", unit_id, 0, facility_code)) if facility_code else _stable_id("fgd-facility", unit_id, ordinal, "independent")
        components = []
        for row in active_rows:
            label = reader.text(workbook, "B.7", f"C{row}", errors, required=True, field_label="碳酸盐组分")
            name_mode = reader.text(workbook, "B.7", f"I{row}", errors, required=current, field_label="名称类型") if current else None
            if name_mode not in {"目录", "自定义"} and current:
                errors.append(ImportMessage("EXB01_CARBONATE_IDENTITY_REQUIRED", "请选择目录或自定义碳酸盐身份。", f"B.7!I{row}", "名称类型"))
            # The original schema has no identity selector. Recognize only
            # the shared exact C.2 identity; Resolver still proves eligibility.
            origin = (InputOrigin.CATALOG if name_mode == "目录" else InputOrigin.CUSTOM) if current else (
                InputOrigin.CATALOG if carbonate_c2_identity(label) is not None else InputOrigin.CUSTOM)
            selected = {field: resolve_fgd_field(field, resolver=resolver, origin=origin,
                carbonate_type=label, accounting_period=context.period, component_count=len(active_rows))
                for field in ("fgd.ratio", "fgd.factor", "fgd.conversion")}
            adopted = {}
            for field, value_col, source_col, parameter_id, unit in (
                ("fgd.ratio", "D", "K", "CAR-PAR-P04B-I", "ratio"),
                ("fgd.factor", "E", "J", "fgd_carbonate_emission_factor_user", "tCO2/t"),
                ("fgd.conversion", "F", "L", "CAR-PAR-P04B-TR", "ratio"),
            ):
                explicit_source = explicit_factor_source if field == "fgd.factor" else explicit_ratios
                source_location = f"B.7!{source_col if explicit_source else value_col}{row}"
                legacy_blank_ratio = not explicit_ratios and field != "fgd.factor" and not _has_value(ws[f"{value_col}{row}"])
                if explicit_source:
                    source_label = reader.text(workbook, "B.7", f"{source_col}{row}", errors,
                        required=True, field_label="参数来源")
                elif field == "fgd.factor":
                    # No J column exists in v1/v2. Exact catalog identity
                    # denotes the old default path; do not invent measured
                    # provenance for an undeclared custom factor.
                    source_label = "缺省值" if origin is InputOrigin.CATALOG else None
                else:
                    # Old schemas have no I/TR source selectors. Their
                    # established blank convention is distinct from v8's
                    # explicit measured blank. Invalid nonempty cells stay
                    # measured and are rejected by the numeric reader.
                    source_label = "缺省值" if legacy_blank_ratio else "实测值"
                result = selected[field]
                source = _SOURCE_LABEL_KINDS.get(source_label)
                if source not in {STANDARD_DEFAULT, MEASURED}:
                    code = ("EXB01_CARBONATE_FACTOR_SOURCE_REQUIRED" if source_label is None else "EXB01_CARBONATE_FACTOR_SOURCE_INVALID") if field == "fgd.factor" else "EXB01_FGD_SOURCE_REQUIRED"
                    message = ("旧模板未声明此因子来源，请在当前模板确认来源后导入。" if not explicit_source else
                               "请明确选择缺省值或实测值，空白不补默认。")
                    errors.append(ImportMessage(code, message, source_location, "参数来源"))
                    adopted[field] = None
                    continue
                issue = validate_parameter_source_policy(field, source, origin=origin,
                    resolved_context=result.context, carbonate_component_count=len(active_rows))
                if issue:
                    code = issue[1]
                    if field == "fgd.ratio" and len(active_rows) > 1:
                        code = "EXB01_MULTI_CARBONATE_CONTENT_REQUIRED"
                    elif source == STANDARD_DEFAULT and field in {"fgd.ratio", "fgd.conversion"}:
                        code = "EXB01_CARBONATE_CONTENT_UNRESOLVED" if field == "fgd.ratio" else "EXB01_CARBONATE_CONVERSION_UNRESOLVED"
                    errors.append(ImportMessage(code, issue[2], source_location, "参数来源"))
                    adopted[field] = None
                    continue
                col = "H" if field == "fgd.factor" and source == MEASURED else value_col
                raw = reader.number(workbook, "B.7", f"{col}{row}", errors, required=source == MEASURED, field_label="脱硫参数")
                if field == "fgd.factor" and current:
                    other = "E" if source == MEASURED else "H"
                    if _has_value(ws[f"{other}{row}"]):
                        errors.append(ImportMessage("EXB01_CARBONATE_FACTOR_SOURCE_CONFLICT", "EF来源与填写列冲突，请清空另一来源列。", f"B.7!{other}{row}", "排放因子"))
                if field == "fgd.ratio" and len(active_rows) > 1 and source == MEASURED and raw is None:
                    errors.append(ImportMessage("EXB01_MULTI_CARBONATE_CONTENT_REQUIRED", "多组分脱硫剂须逐项填写实测含量。", f"B.7!{col}{row}", "组分含量"))
                normalized = policy.divide(raw, Decimal("100")) if unit == "ratio" and raw is not None else raw
                location = f"B.7!{col}{row}"
                if source == STANDARD_DEFAULT:
                    reason = (
                        "按旧版模板的空白约定，采用同次Resolver核验缺省参数。" if legacy_blank_ratio else
                        "按明确选择的标准缺省来源，采用同次Resolver核验参数。" if explicit_source else
                        "按旧版模板的目录缺省约定，采用同次Resolver核验参数。"
                    )
                    adopted[field] = _adopt_exact_default(
                        normalized, result.factor, adopt_factor, reason, errors,
                        ImportMessage(
                            "EXB01_FGD_DEFAULT_MISMATCH", "填写的缺省值与当前适用Resolver值不一致。",
                            location, "脱硫参数",
                        ),
                        valid_cell=raw is not None or not _has_value(ws[f"{col}{row}"]),
                    )
                    if adopted[field] is not None and legacy_blank_ratio:
                        warnings.append(ImportMessage(
                            "EXB01_STANDARD_DEFAULT_APPLIED",
                            "旧版模板该参数空白；已采用当前期间适用的标准缺省值，请核对来源。",
                            f"B.7!{value_col}{row}", "脱硫参数",
                        ))
                else:
                    adopted[field] = _adopt_user_parameter(
                        normalized, parameter_id, unit, location, ParameterSourceKind.MEASURED,
                        warnings, "脱硫参数",
                    )
            components.append(CarbonateComponent(InputValue(amount, "t", source_reference=f"B.7!B{start}"),
                adopted["fgd.ratio"], adopted["fgd.factor"], adopted["fgd.conversion"],
                label, origin, component_id=_stable_id("fgd-component", batch_id, row-start, "component")))
        output.append(FGDInput(components=tuple(components), instance_id=instance_id,
            reagent_name=batch_name, facility_id=facility_id, facility_name=facility_code, batch_id=batch_id, execution_version="FGD_V2"))
        involved.add(SOURCE_FGD)
