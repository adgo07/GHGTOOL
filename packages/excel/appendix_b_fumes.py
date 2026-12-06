"""Table B.6 flue gas workbook input."""
from __future__ import annotations

from decimal import Decimal

from packages.core.errors import DomainValidationError
from packages.standards.carbon_material import FumeIncinerationInput, InputValue, SOURCE_FUME
from packages.standards.carbon_material_fume_segments import (
    FumeMonitoringSegment,
    parse_fume_timestamp,
)

from .ingress import ImportMessage
from .templates import template_capabilities
from .appendix_b_common import (
    _has_value,
    _is_appendix_footer_row,
    _stable_id,
    _user_parameter,
)


def parse_fumes(workbook, context, reader, errors, warnings, output, involved, unit_id, *, policy, segments, template_version):
    error_count = len(errors)
    segmented = template_capabilities(template_version).segmented_fume
    ws = workbook["B.6"]
    stop = next(
        (row for row in range(3, ws.max_row + 1) if _is_appendix_footer_row(ws, row)),
        ws.max_row + 1,
    )
    labels = ("烟气流量", "焦油含量", "低位发热量", "单位热值含碳量", "碳氧化率", "监测段时长")
    for row in range(3, stop):
        if not any(_has_value(ws[f"{col}{row}"]) for col in ("ABCDEFHIJKLM" if segmented else "ABCDEF")):
            continue
        involved.add(SOURCE_FUME)
        values = [
            reader.number(workbook, "B.6", f"{col}{row}", errors, required=True, field_label=label)
            for col, label in zip("ABCDEF", labels)
        ]
        if any(value is None for value in values):
            continue
        q, qvar, hm, fch_value, fox_pct, duration = values
        # B.6 provides a numeric input, not a source selection. P04A has
        # no adopted default binding; numerical equality cannot establish
        # a C.1 fuel factor identity for this separate process parameter.
        warnings.append(ImportMessage(
            "EXB01_SOURCE_REFERENCE_MISSING", "此列没有来源字段；数值作为用户提供参数，来源待补充。",
            f"B.6!D{row}", "单位热值含碳量",
        ))
        fch = _user_parameter(fch_value, "CAR-PAR-P04A-FCH", "tC/GJ", f"B.6!D{row}")
        fox = policy.divide(fox_pct, Decimal("100"))
        identity = {}
        if segmented:
            for col,key,label in (("H","source","排放源编号"),("I","boundary","计量边界编号"),("J","segment","监测段编号"),("K","start","监测开始"),("L","end","监测结束"),("M","unit","时长单位")):
                identity[key] = reader.text(workbook,"B.6",f"{col}{row}",errors,required=True,field_label=label)
            if not all(identity.values()):
                continue
            if identity["unit"] not in {"d","h"}:
                errors.append(ImportMessage("EXB01_FUME_UNIT","监测段时长单位只能为d或h。",f"B.6!M{row}","时长单位"))
                continue
        source_id = _stable_id("fume-source", unit_id, identity["source"]) if segmented else f"fume-{row-2}"
        measurement = FumeIncinerationInput(
            q=InputValue(q,"Nm3/h",source_reference=f"B.6!A{row}"),
            qvar=InputValue(qvar,"mg/Nm3",source_reference=f"B.6!B{row}"),
            hm=InputValue(hm,"GJ/t",source_reference=f"B.6!C{row}"),fch=fch,fox=fox,
            duration=InputValue(duration,identity["unit"] if segmented else "d",source_reference=f"B.6!F{row}"),
            instance_id=source_id,source_name=identity.get("source"),boundary_name=identity.get("boundary"))
        if segmented:
            try:
                segments.append(FumeMonitoringSegment(source_id,
                    _stable_id("fume-boundary",unit_id,identity["source"],identity["boundary"]),
                    _stable_id("fume-segment",unit_id,identity["source"],identity["boundary"],identity["segment"]),
                    parse_fume_timestamp(identity["start"]),parse_fume_timestamp(identity["end"]),measurement))
            except (ValueError,DomainValidationError) as exc:
                errors.append(ImportMessage("EXB01_FUME_INTERVAL",str(exc),f"B.6!K{row}:L{row}","监测区间"))
        else:
            output.append(measurement)
    return len(errors) == error_count
