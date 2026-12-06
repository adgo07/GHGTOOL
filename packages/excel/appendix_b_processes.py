"""Explicit process/material grouping for the current approved template."""
from packages.standards.carbon_material_normalization import MaterialInputLine, MaterialDataSource, MaterialRole
from packages.standards.carbon_material_process_inputs import process_role_component
from .ingress import ImportMessage
from .templates import template_capabilities
from .appendix_b_common import _has_value, _is_appendix_footer_row, _stable_id
from packages.standards.carbon_material import (
    BakingInput, CalcinationInput, GraphitizationInput,
    SOURCE_BAKING, SOURCE_CALCINATION, SOURCE_GRAPHITIZATION,
)


_PROCESS_META = {
    "B.3": (SOURCE_CALCINATION, CalcinationInput, "car-par-k1", "k1", 0),
    "B.4": (SOURCE_BAKING, BakingInput, "car-par-k2", "k2", 1),
    "B.5": (SOURCE_GRAPHITIZATION, GraphitizationInput, "car-par-k3", "k3", 2),
}


def _group_label(sheet,row):
    value=sheet[f"A{row}"].value
    if value is not None:
        return value
    for area in sheet.merged_cells.ranges:
        if area.min_col==1 and area.max_col==1 and area.min_row<=row<=area.max_row:
            return sheet.cell(area.min_row,1).value
    return None


def _parse_structured_processes(workbook,context,reader,errors,warnings,outputs,involved,unit_id,*,resolve_default,adopt_factor,template_version):
    for sheet_name,meta in _PROCESS_META.items():
        source_id,model_type,parameter_id,parameter_name,index=meta
        sheet=workbook[sheet_name]
        stop=next((r for r in range(4,sheet.max_row+1) if _is_appendix_footer_row(sheet,r)),sheet.max_row+1)
        materials={}
        for row in range(4,stop):
            if not any(_has_value(sheet[f"{column}{row}"]) for column in ("DEIJKLM" if template_capabilities(template_version).material_basis else "DE")):
                continue
            category=reader.text(workbook,sheet_name,f"B{row}",errors,required=True,field_label="物料类别")
            name=reader.text(workbook,sheet_name,f"C{row}",errors,required=True,field_label="实际物料名称")
            process=reader.text(workbook,sheet_name,f"G{row}",errors,required=True,field_label="工序名称")
            material=reader.text(workbook,sheet_name,f"H{row}",errors,required=True,field_label="物料序号")
            group=_group_label(sheet,row)
            if not group:
                errors.append(ImportMessage("EXB01_PROCESS_GROUP_REQUIRED","该活动行缺少明确过程分组。",f"{sheet_name}!A{row}","过程分组"))
                continue
            role_kind=process_role_component(sheet_name,group,category)
            if role_kind is None:
                errors.append(ImportMessage("EXB01_PROCESS_ROW_UNMAPPED","物料类别与过程分组不匹配；请选择明确的类别与碳/挥发分分组。",f"{sheet_name}!B{row}","物料类别"))
                continue
            role,component=role_kind
            mass=reader.number(workbook,sheet_name,f"D{row}",errors,required=True,field_label="活动数据")
            percentage=reader.number(workbook,sheet_name,f"E{row}",errors,field_label="碳/挥发分含量")
            source=reader.text(workbook,sheet_name,f"F{row}",errors,field_label="碳/挥发分来源")
            source_kind = {None:MaterialDataSource.MEASURED, "实测值":MaterialDataSource.MEASURED}.get(source)
            extra = {}
            unit = "%"
            if template_capabilities(template_version).material_basis:
                source_kind = {None:MaterialDataSource.MEASURED, "实测值":MaterialDataSource.MEASURED,
                               "计算值":MaterialDataSource.CHEMICAL_CALCULATION}.get(source)
                if template_version == "2.4.0" and source == "收到基换算":
                    source_kind = MaterialDataSource.CHEMICAL_CALCULATION
                mass_basis = reader.text(workbook,sheet_name,f"I{row}",errors,field_label="质量基准")
                comp_basis = reader.text(workbook,sheet_name,f"J{row}",errors,field_label="含量基准")
                moisture = reader.number(workbook,sheet_name,f"K{row}",errors,field_label="收到基水分")
                method = reader.text(workbook,sheet_name,f"L{row}",errors,field_label="换算方法")
                unit = reader.text(workbook,sheet_name,f"M{row}",errors,field_label="含量单位") or "%"
                bases = {None:"RECEIVED", "收到基":"RECEIVED", "干基":"DRY"}
                extra = {"mass_basis":bases.get(mass_basis, "UNKNOWN"),
                         "composition_basis":bases.get(comp_basis, "UNKNOWN"),
                         "moisture_received_percent":moisture,
                         "conversion_method": {None:None, "按收到基水分归一":"DRY_TO_RECEIVED_MOISTURE"}.get(method, "UNKNOWN")}
            if source_kind is None:
                errors.append(ImportMessage("EXB01_PROCESS_SOURCE_UNSUPPORTED","请选择此模板支持的材料来源。",f"{sheet_name}!F{row}","碳/挥发分来源"))
                source_kind = MaterialDataSource.STANDARD_DEFAULT
            if not all((name,process,material)):
                continue
            key=(process,material)
            entry=materials.setdefault(key,{"role":role,"name":name,"masses":[],"fixed":[],"volatile":[], "extra":extra, "sources":{}, "units":{}})
            if entry["extra"] != extra:
                errors.append(ImportMessage("EXB01_PROCESS_BASIS_MISMATCH","同一物料两行的基准、水分和方法必须一致。",f"{sheet_name}!I{row}","基准换算"))
            entry["sources"][component] = source_kind
            entry["units"][component] = unit
            if entry["role"] is not role or entry["name"]!=name:
                errors.append(ImportMessage("EXB01_PROCESS_IDENTITY_MISMATCH","同一工序与物料序号必须对应同一类别和实际名称；新物料请使用独立序号。",f"{sheet_name}!C{row}","物料归属"))
                continue
            if mass is not None:entry["masses"].append((row,mass))
            if percentage is not None:entry[component].append((row,percentage))
        processes={}
        for (process,material),entry in materials.items():
            masses=entry["masses"]
            if len({mass for _,mass in masses})>1:
                errors.append(ImportMessage("EXB01_PROCESS_PAIRED_MASS_MISMATCH","同一物料碳与挥发分行的活动数据必须完全一致；不相加或猜测。",f"{sheet_name}!D{masses[-1][0]}","活动数据"))
            for component in ("fixed","volatile"):
                if len(entry[component])>1:
                    errors.append(ImportMessage("EXB01_PROCESS_DUPLICATE_COMPONENT","同一工序和物料序号存在重复组分；新增物料请给出独立序号。",f"{sheet_name}!E{entry[component][1][0]}","碳/挥发分含量"))
            line=MaterialInputLine(line_id=_stable_id("material",unit_id,sheet_name,process,material),role=entry["role"],name=entry["name"],
                mass_t=masses[0][1] if masses else None,
                fixed_carbon_percent=entry["fixed"][0][1] if entry["fixed"] else None,
                fixed_carbon_source=entry["sources"].get("fixed",MaterialDataSource.MEASURED),
                volatile_matter_percent=entry["volatile"][0][1] if entry["volatile"] else None,
                volatile_matter_source=entry["sources"].get("volatile",MaterialDataSource.MEASURED),
                fixed_carbon_unit=entry["units"].get("fixed","%"),
                volatile_matter_unit=entry["units"].get("volatile","%"), **entry["extra"])
            processes.setdefault(process,[]).append(line)
        for process,lines in processes.items():
            factor=resolve_default(parameter_id,context.period)
            parameter=adopt_factor(factor,"采用当前期间Resolver核验的标准一般参数。") if factor else None
            # Business process names are unique within this workbook; no technical ID is requested from users.
            outputs[index].append(model_type(instance_id=_stable_id("process",unit_id,sheet_name,process),instance_name=process,material_rows=tuple(lines),**{parameter_name:parameter}))
            involved.add(source_id)


def _dynamic_process_role(sheet, group, position):
    normalized_group = "".join((group or "").split())
    if sheet == "B.3":
        slots = {
            "进入煅烧炉的碳": ((MaterialRole.CALCINATION_FEED, "fixed"),),
            "进入煅烧炉的挥发分": ((MaterialRole.CALCINATION_FEED, "volatile"),),
            "输出煅烧炉的碳": (
                (MaterialRole.CALCINED_PRODUCT, "fixed"),
                (MaterialRole.UNDERBURN_RECOVERED, "fixed"),
                (MaterialRole.CARBON_DUST, "fixed"),
            ),
            "输出煅烧炉的挥发分": ((MaterialRole.CALCINED_PRODUCT, "volatile"),),
        }
    elif sheet == "B.4":
        slots = {
            "进入焙烧(炭化)的碳a": (
                (MaterialRole.BAKING_FILLER, "fixed"),
                (MaterialRole.GREEN_BAKING_PRODUCT, "fixed"),
            ),
            "进入焙烧(炭化)的挥发分": (
                (MaterialRole.BAKING_FILLER, "volatile"),
                (MaterialRole.GREEN_BAKING_PRODUCT, "volatile"),
            ),
            "输出焙烧(炭化)炉的碳": (
                (MaterialRole.BAKING_BYPRODUCT, "fixed"),
                (MaterialRole.BAKED_PRODUCT, "fixed"),
            ),
        }
    elif sheet == "B.5":
        slots = {
            "进入石墨化炉的碳": (
                (MaterialRole.GRAPHITIZATION_PACKING, "fixed"),
                (MaterialRole.GREEN_GRAPHITIZATION_PRODUCT, "fixed"),
            ),
            "进入石墨化炉的挥发分": ((MaterialRole.GRAPHITIZATION_PACKING, "volatile"),),
            "输出石墨化炉的碳": (
                (MaterialRole.GRAPHITIZATION_BYPRODUCT, "fixed"),
                (MaterialRole.GRAPHITIZED_PRODUCT, "fixed"),
            ),
        }
    else:
        return None
    group_slots = slots.get(normalized_group)
    if not group_slots:
        return None
    if len(group_slots) == 1:
        return group_slots[0]
    return group_slots[position - 1] if 1 <= position <= len(group_slots) else None


def _parse_legacy_processes(workbook, context, reader, errors, warnings, outputs, involved, unit_id, *, resolve_default, adopt_factor):
    for sheet_name, meta in _PROCESS_META.items():
        source_id, model_type, default_parameter_id, parameter_name, index = meta
        ws = workbook[sheet_name]
        stop = next((r for r in range(4, ws.max_row + 1)
                     if _is_appendix_footer_row(ws, r)), ws.max_row + 1)
        active_by_group = {}
        current_group = None
        group_positions = {}
        for row in range(4, stop):
            a = ws[f"A{row}"].value
            if isinstance(a, str) and a.strip():
                current_group = " ".join(a.split())
            if current_group is None:
                if any(_has_value(ws[f"{col}{row}"]) for col in "CD"):
                    errors.append(ImportMessage(
                        "EXB01_PROCESS_GROUP_REQUIRED",
                        "该活动行缺少可识别的附录B过程分组；请恢复 A 列组标签。",
                        f"{sheet_name}!A{row}", "过程分组",
                    ))
                continue
            group_positions[current_group] = group_positions.get(current_group, 0) + 1
            if any(_has_value(ws[f"{col}{row}"]) for col in "CD"):
                name = reader.text(workbook, sheet_name, f"B{row}", errors, field_label="物料名称")
                active_by_group.setdefault(current_group, []).append((row, group_positions[current_group], name))
        material_records = {}
        for group, rows in active_by_group.items():
            for row, position, name in rows:
                role_kind = _dynamic_process_role(sheet_name, group, position)
                if role_kind is None:
                    errors.append(ImportMessage("EXB01_PROCESS_ROW_UNMAPPED", "该活动行无法依据附录B的过程分组和固定角色槽唯一映射；请恢复明确的过程分组结构。", f"{sheet_name}!B{row}", "物料名称"))
                    continue
                role, component = role_kind
                if not name:
                    errors.append(ImportMessage("EXB01_PROCESS_MATERIAL_NAME_REQUIRED", "活动行缺少物料名称。", f"{sheet_name}!B{row}", "物料名称"))
                    continue
                mass = reader.number(workbook, sheet_name, f"C{row}", errors, required=_has_value(ws[f"D{row}"]), field_label="活动数据")
                percentage = reader.number(workbook, sheet_name, f"D{row}", errors, field_label="碳/挥发分含量")
                source = reader.text(workbook, sheet_name, f"E{row}", errors, field_label="碳/挥发分来源")
                if source not in (None, "实测值"):
                    errors.append(ImportMessage("EXB01_PROCESS_SOURCE_UNSUPPORTED", "该表的碳/挥发分来源仅支持“实测值”。", f"{sheet_name}!E{row}", "碳/挥发分来源"))
                key = (role, name)
                record = material_records.setdefault(key, {"masses": [], "fixed": [], "volatile": []})
                if mass is not None:
                    record["masses"].append((row, mass))
                if percentage is not None:
                    record[component].append((row, percentage))
        material_rows = []
        for ordinal, ((role, name), values) in enumerate(material_records.items(), 1):
            masses = values["masses"]
            if len(masses) > 1:
                if len({mass for _, mass in masses}) > 1:
                    errors.append(ImportMessage("EXB01_PROCESS_PAIRED_MASS_MISMATCH", "同名物料的碳与挥发分行活动数据必须完全一致；不能相加或猜测。", f"{sheet_name}!C{masses[-1][0]}", "活动数据"))
                mass = masses[0][1]
            else:
                mass = masses[0][1] if masses else None
            for comp in ("fixed", "volatile"):
                if len(values[comp]) > 1:
                    errors.append(ImportMessage("EXB01_PROCESS_DUPLICATE_COMPONENT", "同一过程、物料名称和组分出现多个活动行，无法判断是否为新增过程实例。", f"{sheet_name}!D{values[comp][1][0]}", "碳/挥发分含量"))
            fixed = values["fixed"][0][1] if values["fixed"] else None
            volatile = values["volatile"][0][1] if values["volatile"] else None
            material_rows.append(MaterialInputLine(
                line_id=_stable_id("material", unit_id, sheet_name, ordinal), role=role, name=name, mass_t=mass,
                fixed_carbon_percent=fixed, fixed_carbon_source=MaterialDataSource.MEASURED,
                volatile_matter_percent=volatile, volatile_matter_source=MaterialDataSource.MEASURED,
            ))
        if not material_rows:
            continue
        factor = resolve_default(default_parameter_id, context.period)
        parameter = adopt_factor(factor, "采用当前期间 Resolver 核验的标准一般参数。") if factor else None
        instance_id = {"B.3": "calcination-1", "B.4": "baking-1", "B.5": "graphitization-1"}[sheet_name]
        process = model_type(instance_id=instance_id, material_rows=tuple(material_rows), **{parameter_name: parameter})
        outputs[index].append(process)
        involved.add(source_id)


def parse_processes(workbook, context, reader, errors, warnings, outputs, involved, unit_id, *, resolve_default, adopt_factor, template_version="1.0.0"):
    if template_capabilities(template_version).structured_processes:
        return _parse_structured_processes(
            workbook, context, reader, errors, warnings, outputs,
            involved, unit_id, template_version=template_version,
            resolve_default=resolve_default, adopt_factor=adopt_factor,
        )
    return _parse_legacy_processes(workbook,context,reader,errors,warnings,outputs,involved,unit_id,
                                   resolve_default=resolve_default, adopt_factor=adopt_factor)
