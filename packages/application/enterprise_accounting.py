"""Industry enterprise workspaces and projections for the shared formal-record service."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import DecimalException
from functools import partial
from uuid import uuid4
import re

from packages.standards.industry_formula import NUMERIC_CONTRACT_VERSION, NUMERIC_PROFILE_ID
from packages.standards.industry_factor_policy import FLUOROCHEMICAL, GRID, annual_factor_form, resolve_annual_factor_inputs
from packages.core.errors import IssueLevel, ValidationProblem
from packages.core.models import (AccountingInput, AccountingPeriod, AccountingRecord, CalculationLine,
    CalculationResult, NationalFactorSnapshot, ParameterSelectionMethod, ParameterSnapshot, PeriodType)
from packages.core.parameter_resolution import accounting_local_date
from packages.core.xml_text import unsupported_xml_character
from .canonical_input_errors import CanonicalInputCodecError
from .reporting.industry_display import display_amount, display_parameter
from .reporting.supplementary import CEMENT_REPORT_FIELDS, SUPPLEMENTARY_FIELDS, export_evidence_sections, supplementary_defaults
from .reporting.types import ReportCell, ReportModel, ReportRow, ReportSection, ReportTable
from .standard_profiles import BUILDING_GYPSUM_IDENTITY
from .standard_registry import (
    DESKTOP_PROJECT_CAPABILITIES,
    OfflineEdition,
    StandardImplementation,
)

COMMON_FIELDS = (("year","核算年度","年"),("enterprise_name","企业名称（选填）",""),
                 ("scope_confirmed","本年度边界及活动已核对，空表表示无该项活动","是/否"))


def __getattr__(name):
    if name == "INDUSTRIES":
        from .enterprise_registry import INDUSTRIES
        return INDUSTRIES
    raise AttributeError(name)


def industry_module(standard_id):
    if standard_id == BUILDING_GYPSUM_IDENTITY[0]:
        from packages.standards.building_gypsum import ENTERPRISE
        return ENTERPRISE
    from .enterprise_registry import industry_module as load_full_product_industry
    return load_full_product_industry(standard_id)


def _json(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(",",":"))


@dataclass(frozen=True)
class EnterpriseInput:
    standard_id: str
    input_id: str
    data: str

    @classmethod
    def make(cls,standard_id,input_id,header,tables):
        return cls(standard_id,input_id,_json({"header":header,"tables":tables}))

    def unpack(self):
        return json.loads(self.data)

    @property
    def enterprise_name(self) -> str | None:
        """Expose the industry header's enterprise name for saved project history."""
        name = self.unpack()["header"].get("enterprise_name")
        return name if isinstance(name, str) else None


class EnterpriseCodec:
    CANONICAL_INPUT_CODEC_VERSION = 1

    def __init__(self, standard_id, implementation):
        self.standard_id = standard_id
        self.implementation = implementation

    def encode_canonical_input(self, value):
        return _json({"standard":value.standard_id,"id":value.input_id,"data":value.unpack()})

    def decode_canonical_input(self, text):
        doc = json.loads(text)
        if not isinstance(doc, dict) or set(doc) != {"standard", "id", "data"}:
            raise CanonicalInputCodecError("行业项目数据格式错误。")
        standard = doc["standard"]
        identifier = doc["id"]
        data = doc["data"]
        if (standard != self.standard_id
                or not isinstance(identifier, str) or not identifier.strip()
                or not isinstance(data, dict) or set(data) != {"header", "tables"}):
            raise CanonicalInputCodecError("行业项目身份或数据格式错误。")
        try:
            spec = annual_factor_form(self.standard_id, self.implementation().FORM_SPEC)
            validate_form(spec, data["header"], data["tables"])
        except ValueError as exc:
            raise CanonicalInputCodecError(str(exc)) from exc
        return EnterpriseInput.make(standard, identifier, data["header"], data["tables"])


@dataclass(frozen=True)
class EnterpriseEvidence:
    input_snapshot: AccountingInput
    standard_version: str
    effective_rule_ids: tuple
    raw_input_snapshot_json: str
    trace_snapshot_json: str
    provenance_snapshot_json: str
    reporting_snapshot_json: str
    report_qualification_json: str


@dataclass(frozen=True)
class EnterpriseOutcome:
    input: EnterpriseInput
    algorithm_version: str
    problems: tuple
    result: CalculationResult | None = None
    parameter_snapshots: tuple = ()
    evidence: EnterpriseEvidence | None = None
    record: AccountingRecord | None = None

    @property
    def successful(self):
        return self.result is not None

    @property
    def blocked(self):
        return not self.successful


def validate_form(spec, header, tables):
    if not isinstance(header, dict) or not isinstance(tables, dict):
        raise ValueError("企业信息和明细表格式有误。")
    known_headers = {field[0] for field in (*COMMON_FIELDS, *spec["headers"])}
    if header.keys() - known_headers or tables.keys() - spec["tables"].keys():
        raise ValueError("本版行业模板没有对应的输入项目。请核对标准编号和标准版本。")
    for key, rows in tables.items():
        label, fields = spec["tables"][key]
        allowed = {field[0] for field in fields}
        if not isinstance(rows, list):
            raise ValueError(f"{label}须按行提供。")
        for index, row in enumerate(rows, 1):
            if not isinstance(row, dict) or row.keys() - allowed:
                raise ValueError(f"{label}第 {index} 行格式或字段有误。")


def _validate_reportable_input(spec, header, tables):
    for key, label, _ in (*COMMON_FIELDS, *spec["headers"]):
        if character := unsupported_xml_character(header.get(key)):
            raise ValueError(f"企业信息中的{label}含不支持的字符 {character}，请删除该字符后重试。")
    for key, rows in tables.items():
        title, fields = spec["tables"][key]
        for index, row in enumerate(rows, 1):
            for field, label, _ in fields:
                if character := unsupported_xml_character(row.get(field)):
                    raise ValueError(f"{title}第 {index} 行的{label}含不支持的字符 {character}，请删除该字符后重试。")


def _reported_input_layout(spec, header, tables):
    """Freeze the business labels for fields actually supplied with this record."""
    def supplied_fields(fields, rows):
        return [(key, label, unit) for key, label, unit in fields
                if any(row.get(key) not in (None, "") for row in rows)]

    return {
        "headers": supplied_fields((*COMMON_FIELDS, *spec["headers"]), [header]),
        "tables": [
            (key, title, supplied_fields(fields, tables[key]))
            for key, (title, fields) in spec["tables"].items() if tables.get(key)
        ],
    }


class EnterpriseCalculator:
    def __init__(self, standard_id, implementation_date=None, *,
                 implementation=None, method="calculate_enterprise", title=None):
        if implementation is None:
            if standard_id == BUILDING_GYPSUM_IDENTITY[0]:
                from packages.standards.building_gypsum import BUILDING_GYPSUM_TITLE
                title = BUILDING_GYPSUM_TITLE
            else:
                from .enterprise_registry import INDUSTRIES
                title, _, method = INDUSTRIES[standard_id]
            implementation = partial(industry_module, standard_id)
        self.standard_id = standard_id
        self.implementation_date = implementation_date
        self.implementation = implementation
        self.method = method
        self.title = title

    def calculate(self,value,*,calculated_at=None):
        if not isinstance(value,EnterpriseInput) or value.standard_id != self.standard_id:
            raise ValueError("输入与当前行业不匹配。")
        now = calculated_at or datetime.now(timezone.utc)
        module = self.implementation()
        data = value.unpack()
        try:
            spec = annual_factor_form(self.standard_id, module.FORM_SPEC)
            validate_form(spec, data["header"], data["tables"])
            _validate_reportable_input(spec, data["header"], data["tables"])
            header, tables, reviewed_factors = resolve_annual_factor_inputs(
                self.standard_id, module.FORM_SPEC, data["header"], data["tables"],
                as_of=accounting_local_date(now),
            )
            payload = module.prepare_enterprise(header, tables)
            result = getattr(module, self.method)(payload)
        except ValueError as exc:
            problem = ValidationProblem("IND-VAL-INPUT",IssueLevel.ERROR,str(exc))
            return EnterpriseOutcome(value,"", (problem,))
        except DecimalException:
            problem = ValidationProblem("IND-VAL-NUMBER", IssueLevel.ERROR, "输入数值超出计算范围，请检查数量、单位及参数。")
            return EnterpriseOutcome(value, "", (problem,))
        year=int(result["year"])
        period=AccountingPeriod(PeriodType.ANNUAL,date(year,1,1),date(year,12,31))
        name=str(data["header"].get("enterprise_name") or "").strip() or None
        core_input=AccountingInput(value.input_id,self.standard_id,period,name)
        version = result["algorithm_version"] + "-NCSC2"
        warnings=tuple(ValidationProblem("IND-DATA-NOTE",IssueLevel.WARNING,str(msg)) for msg in result["warnings"])
        if self.implementation_date and period.start < self.implementation_date:
            warnings += (ValidationProblem(
                "IND-STANDARD-PERIOD", IssueLevel.WARNING,
                f"核算年度包含早于本版标准实施日 {self.implementation_date.isoformat()} 的日期，请核对所选标准版本。",
            ),)
        lines = tuple(
            CalculationLine(line["line_key"], line["source_key"], line["gas_id"], line["amount"], line["unit"])
            for line in result["lines"]
        )
        formal=CalculationResult(f"result.{uuid4().hex}",self.standard_id,version,lines,result["total_tco2e"],result.get("total_unit","tCO₂e"),now,warnings)
        snapshots=[]
        formula_parameters = result["parameter_snapshots"]
        if self.standard_id == GRID:
            # The source review already supplies the selected factor and its physical quantity.
            formula_parameters = [item for item in formula_parameters if item["key"] != "electricity_factor"]
        if self.standard_id == FLUOROCHEMICAL and any(item["key"] == "gwp" for item in reviewed_factors):
            # The source review records the approved identity and source for each F-gas GWP.
            formula_parameters = [item for item in formula_parameters if item["key"] != "gwp"]
        parameters = (*formula_parameters, *reviewed_factors)
        for i,item in enumerate(parameters,1):
            declared=item.get("selection_method")
            method=ParameterSelectionMethod(declared) if declared in {m.value for m in ParameterSelectionMethod} else (
                ParameterSelectionMethod.STANDARD_REQUIRED if item.get("official_url") else ParameterSelectionMethod.MANUAL_OVERRIDE)
            official=method in (ParameterSelectionMethod.SYSTEM_RECOMMENDED,ParameterSelectionMethod.STANDARD_REQUIRED)
            source_id=item.get("source_id") or (self.standard_id if official else None)
            version_id=item.get("version") or None
            if version_id and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}",version_id):
                version_id=None
            key=item["key"]
            parameter_id=key if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}",key) else f"parameter.{i}"
            national_factor = None
            if item.get("binding_id"):
                national_factor = NationalFactorSnapshot(
                    verification_id=item["verification_id"],
                    entry_revision=item["entry_revision"],
                    binding_id=item["binding_id"],
                    binding_revision=item["binding_revision"],
                    asset_version=item["asset_version"],
                    asset_sha256=item["asset_sha256"],
                    published_at=date.fromisoformat(item["publication_date"]) if item["publication_date"] else None,
                    source_url=item["official_url"],
                    original_value=item["original_value"],
                    original_unit=item["original_unit"],
                )
            snapshots.append(ParameterSnapshot(f"parameter.{i}",parameter_id,item.get("factor_id"),item["value"],item["unit"],
                source_id,version_id,
                method,
                {ParameterSelectionMethod.STANDARD_REQUIRED: "标准指定", ParameterSelectionMethod.SYSTEM_RECOMMENDED: "采用参考值",
                 ParameterSelectionMethod.USER_SELECTED_LIBRARY_VALUE: "选用已核验的国家库因子"}.get(method, "本项目采用值"),
                self.standard_id, now, factor_version=item.get("verification_id"),
                source_location=item.get("location") or item.get("clause") or None,
                factor_year=item.get("factor_year"), national_factor=national_factor))
        trace = {key: value for key, value in result.items() if key not in ("input_snapshot", "parameter_snapshots")}
        trace.update(numeric_contract_version=NUMERIC_CONTRACT_VERSION, numeric_profile_id=NUMERIC_PROFILE_ID,
                     algorithm_version=version)
        rule_ids = (*(result.get("rule_ids") or [result["algorithm_version"]]), "GHG-POL-NCSC-001")
        evidence=EnterpriseEvidence(core_input,result["standard_version"],rule_ids,
            _json({"header":data["header"],"tables":data["tables"],"adopted_input":result["input_snapshot"]}),
            _json(trace),_json({"parameters":parameters}),
            _json({"standard_name":self.title,"year":year,
                   "input_layout":_reported_input_layout(spec, data["header"], data["tables"])}),_json({"annual":True}))
        return EnterpriseOutcome(value,version,warnings,formal,tuple(snapshots),evidence)


def enterprise_report(record, raw, trace, provenance, reporting, qualification, *, title=None, supplementary_info=None, **kwargs):
    std = record.standard_id
    period = record.input_snapshot.period
    period_end = getattr(period, "end", None)
    period_text = f"{period.start.isoformat()} 至 {period_end.isoformat()}" if period_end else f"{period.start.year} 年"
    title = reporting.get("standard_name") or title
    if not title:
        from .enterprise_registry import INDUSTRIES
        title = INDUSTRIES[std][0]
    supplementary = supplementary_defaults(record, reporting, record.created_at.date().isoformat())
    supplementary.update(supplementary_info or {})
    trace_lines = trace.get("lines", ())
    disclosures = trace.get("separate_information", ())
    info = (
        ("企业名称", str(supplementary["enterprise_name"] or "未填写")),
        ("标准", f"GB/T 32151.{std.split('_')[2]}—{record.standard_version}"),
        *((label, str(supplementary[key])) for key, label in SUPPLEMENTARY_FIELDS[1:] if supplementary[key]),
        *((label, str(supplementary.get(key) or "未填写"))
          for key, label in CEMENT_REPORT_FIELDS
          if std == "gbt_32151_8_2023"),
        *((row["label"], row["value"]) for row in disclosures if row.get("kind") == "disclosure_outsourcing_note"
          and std == "gbt_32151_9_2023"),
    )

    def table(key,title,columns,entries):
        return ReportTable(key,title,columns,tuple(ReportRow(tuple(ReportCell(str(v)) for v in row)) for row in entries))

    balance=[(line["label"],display_amount(line["amount"]),line["unit"]) for line in trace_lines]
    balance.append(("企业合计",display_amount(record.calculation_result.total_amount),record.calculation_result.total_unit))
    totals=table("results","年度排放量",("项目","数值","单位"),balance)
    summary=[totals]
    secondary=[(row["label"],display_amount(row["amount"]),row["unit"]) for row in trace.get("secondary_results",())]
    if secondary:
        summary.append(table("production","生产或工序口径（单列）",("对象","数值","单位"),secondary))
    separate=[(row.get("label",""),row.get("value",""),row.get("unit","")) for row in disclosures]
    disclosure_evidence = ["；".join(str(row[key]) for key in ("method", "source", "clause") if row.get(key))
                           for row in disclosures]
    captions={"purchased_green_mwh":("外购绿电","MWh"),"alternative_fuel_note":("替代燃料",""),
              "waste_note":("废弃物处置",""),"other_ccus_note":("其他碳捕集利用与封存","")}
    for key,value in trace.get("separate_items",{}).items():
        label,unit=captions.get(key,("其他单报信息",""))
        if value not in (None,""):
            separate.append((label,value,unit))
    unit_totals = trace.get("unit_totals", {})
    if unit_totals and (len(unit_totals) > 1 or "企业" not in unit_totals):
        summary.append(table("units","核算单元排放量",("核算单元","数值","单位"),
                             ((label, display_amount(value), record.calculation_result.total_unit) for label, value in unit_totals.items())))

    # Keep non-additive amounts separate. The trace already carries the adopted
    # physical quantities, including datasets frozen before these report rows existed.
    details = trace.get("trace")
    if std == "gbt_32151_1_2015":
        sold_power_mwh = raw.get("adopted_input", {}).get("sold_power_mwh")
        if sold_power_mwh not in (None, ""):
            separate.append(("外售电量", sold_power_mwh, "MWh"))
    if isinstance(details, dict) and std == "gbt_32151_2_2015":
        for key,label,unit in (("supply_mwh","省网供电量","MWh"),("loss_mwh","输配电损失电量","MWh"),
                               ("released_sf6_kg","设备检修与退役释放 SF₆","kg")):
            if key in details:
                separate.append((label,details[key],unit))
    elif isinstance(details,list):
        for item in details:
            method = item.get("method")
            label = None
            if method == "green_power":
                label = "外购绿电" if item.get("source") == "外购" else "自产自用绿电"
            elif method == "postmining_factor" and std == "gbt_32151_11_2026":
                label = item["activity"]+" · 矿后甲烷"
            elif item.get("route") and item.get("clause") == "6.2.6 及附录D.1":
                label = item["activity"]+" · "+item["route"]+("（已计入总量）" if item["included"] else "（仅单列）")
                if "purchased_mwh" in item:
                    separate.append((item["activity"]+" · 非化石购电量",item["purchased_mwh"],"MWh"))
            if label is not None:
                separate.append((label,item["physical_amount"],item["unit"]))
    if separate:
        if any(disclosure_evidence):
            sources = disclosure_evidence + [""] * (len(separate) - len(disclosure_evidence))
            summary.append(table("separate","单独报告事项",("事项","数值或说明","单位","方法、来源或条款"),
                                 ((*entry, evidence) for entry, evidence in zip(separate, sources))))
        else:
            summary.append(table("separate","单独报告事项",("事项","数值或说明","单位"),separate))
    from .reporting.annual_sources import parameter_rows
    params, missing_parameter_sources = parameter_rows(raw, trace, provenance, standard_id=std)
    sections=[ReportSection("enterprise","年度核算",tuple(summary),tuple(f"{k}：{v}" for k,v in info))]
    if std == GRID and "lines" in trace:
        from .reporting.grid_appendix import grid_appendix
        sections.extend(grid_appendix(record, raw, trace, provenance))
    layout = reporting.get("input_layout")
    if not isinstance(raw.get("header"), dict) or not isinstance(raw.get("tables"), dict):
        layout = None
    if layout and "lines" in trace and std == "gbt_32151_1_2015":
        from .reporting.power_appendix import power_appendix
        sections.extend(power_appendix(record, raw, trace, provenance))
    elif layout and "lines" in trace and std == "gbt_32151_8_2023":
        from .reporting.cement_appendix import cement_appendix
        sections.extend(cement_appendix(record, raw, trace))
    if layout and "lines" in trace and raw.get("adopted_input") and "parameters" in provenance:
        from .reporting.annual_format import report_formats
        profile = report_formats()[std]
        if profile.get("summary_components"):
            from .reporting.component_summary import component_summary
            sections.extend(component_summary(record, raw, trace))
        if profile.get("transfers"):
            from .reporting.transfer_schedules import transfer_schedules
            sections.extend(transfer_schedules(record, raw, trace, provenance))
        if std != "gbt_32151_39_2025":
            from .reporting.fuel_schedules import fuel_schedule
            sections.extend(fuel_schedule(record, raw, trace, provenance))
        if std == "gbt_32151_50_2025":
            from .reporting.industry_annex import refrigerant_appendix
            sections.extend(refrigerant_appendix(raw, trace, provenance))
        if std == "gbt_32151_49_2026":
            from .reporting.landfill_appendix import landfill_summary
            sections.extend(landfill_summary(record, raw, trace))
        if std == "gbt_32151_3_2015":
            from .reporting.magnesium_appendix import magnesium_appendix
            sections.extend(magnesium_appendix(record, raw, trace))
        if std == "gbt_32151_4_2026":
            from .reporting.industry_annex import aluminium_annex
            sections.append(aluminium_annex(record, raw, trace, reporting["input_layout"]))
        if std in {"gbt_32151_18_2024", "gbt_32151_51_2025"}:
            from .reporting.metal_forming_appendix import forming_appendix
            sections.extend(forming_appendix(record, raw, trace, supplementary))
        if std == "gbt_32151_52_2025":
            from .reporting.industry_annex import ceramic_annex
            sections.extend(ceramic_annex(record, raw, trace))
        if std in {"gbt_32151_35_2025", "gbt_32151_36_2024", "gbt_32151_37_2024",
                   "gbt_32151_38_2024", "gbt_32151_39_2025", "gbt_32151_40_2025"}:
            from .reporting.industry_annex import energy_annex
            sections.extend(energy_annex(record, raw, trace, provenance))
    if params:
        show_source = any(row.source or row.links for row in params)
        columns = ("适用对象", "参数", "采用值（单位）")
        if show_source:
            columns += ("来源与定位",)
        parameter_rows_for_report = []
        parameter_links = tuple(dict.fromkeys(link for row in params for link in row.links))
        link_numbers = {link: index for index, link in enumerate(parameter_links, 1)}
        for row in params:
            shown_value = display_parameter(row.value, row.label, row.unit)
            cells = (
                ReportCell(row.applies_to),
                ReportCell(row.label),
                ReportCell(f"{shown_value} {row.unit}".strip(),
                           source_detail=f"采用原值：{row.value} {row.unit}".strip() if shown_value != row.value else None),
            )
            if show_source:
                references = "、".join(str(link_numbers[link]) for link in row.links)
                marker = f"［{references}］" if references else ""
                cells += (ReportCell((row.source or ("官方来源" if marker else "当时未记录")) + marker,
                                     source_detail=row.source_detail or None),)
            parameter_rows_for_report.append(ReportRow(cells))
        notes = tuple(f"［{index}］{link}" for index, link in enumerate(parameter_links, 1))
        if missing_parameter_sources and not show_source:
            notes = ("上述参数的来源当时未记录。", *notes)
        adopted_table = ReportTable("adopted", "采用的活动数据及参数", columns,
                                    tuple(parameter_rows_for_report), footnotes=notes)
        sections.append(ReportSection("parameters", "核算依据", (adopted_table,)))
    if layout:
        contributions = [
            (line["label"], line.get("clause") or "当时未记录", display_amount(line["amount"]), line["unit"])
            for line in trace_lines
        ]
        if contributions:
            total_text = f"{display_amount(record.calculation_result.total_amount)} {record.calculation_result.total_unit}"
            note = f"本次核算的企业合计为 {total_text}。"
            sections.append(ReportSection("calculation", "核算分项复核", (
                table("calculation-lines", "各分项排放或扣减量",
                      ("分项", "计算依据", "计算值（含正负号）", "单位"), contributions),
            ), (note,)))
        inputs = []
        groups = [("企业信息", layout["headers"], [raw["header"]])]
        groups.extend((label, fields, raw["tables"].get(key, ())) for key, label, fields in layout["tables"])
        for group_number, (label, fields, rows) in enumerate(groups):
            entries = []
            for row_number, row in enumerate(rows, 1):
                source = row.get("source_note") or ("当时未记录" if group_number else "")
                first = True
                for key, caption, unit in fields:
                    value = row.get(key)
                    if value not in (None, ""):
                        if isinstance(value, bool):
                            value = "是" if value else "否"
                        entries.append((row_number, caption, value, unit, source if first else ""))
                        first = False
            if entries:
                inputs.append(table(f"input-{group_number}", label, ("原表行", "填报项目", "原始填报值", "单位或选项", "本行来源说明"), entries))
        sections.append(ReportSection("inputs", "企业填报资料", tuple(inputs)))
    cover_fields = ()
    if layout:
        from .reporting.annual_format import CHECKED_SIGNATURE_EDITIONS, arrange_annual_report
        sections = arrange_annual_report(std, sections, info, supplementary)
        total_text = f"{display_amount(record.calculation_result.total_amount)} {record.calculation_result.total_unit}"
        detail = "各分项、单位和条款见本报告的核算分项复核。" if trace_lines else ""
        sections += (ReportSection("conclusion", "核算结论", (), (
            f"{period_text}的企业排放合计为 {total_text}。{detail}",
        )),)
        subject_label = "报告主体（盖章）" if std in CHECKED_SIGNATURE_EDITIONS else "报告主体"
        cover_fields = ((subject_label, str(supplementary["enterprise_name"] or "")),
                        ("编制日期", str(supplementary["prepared_on"] or "")))
    else:
        sections.extend(export_evidence_sections(supplementary))
    notices = tuple(p.message for p in record.problems)
    missing_evidence = [name for name, present in (
        ("分项核算", "lines" in trace), ("参数来源", "parameters" in provenance),
        ("原始填报", layout is not None),
    ) if not present]
    if missing_evidence:
        notices += (f"以下资料当时未完整记录：{'、'.join(missing_evidence)}。编制稿列出已保存的核算资料。",)
    return ReportModel("1",record.record_id,title+"温室气体排放核算报告（编制稿）",record.standard_version,
        period_text,str(supplementary["prepared_on"] or ""),info,
        tuple(sections),notices,
        supplementary_note=None if layout else str(supplementary["supplementary_note"] or "") or None,
        layout_id="industry-annual-v2" if layout else "industry-annual-v1",
        compact_pagination=True, cover_fields=cover_fields)


def create_enterprise_implementation(standard_id, title, implementation, method="calculate_enterprise"):
    def workbook(catalog, preview):
        from .enterprise_workbook import EnterpriseWorkbookAdapter
        return EnterpriseWorkbookAdapter(standard_id, preview, implementation=implementation)

    def calculator(catalog):
        lookup = getattr(catalog, "standard_implementation_date", None)
        return EnterpriseCalculator(
            standard_id, lookup(standard_id) if lookup else None,
            implementation=implementation, method=method, title=title,
        )

    return StandardImplementation(
        standard_id=standard_id,
        version=standard_id.split("_")[-1],
        title=title,
        editor_key="industry_enterprise",
        calculator_factory=calculator,
        excel_factory=workbook,
        report_factory=partial(enterprise_report, title=title),
        accepts_input=lambda value: isinstance(value, EnterpriseInput) and value.standard_id == standard_id,
        input_codec_factory=partial(EnterpriseCodec, standard_id, implementation),
        offline_capabilities=((OfflineEdition.DESKTOP_FULL, DESKTOP_PROJECT_CAPABILITIES),),
    )
