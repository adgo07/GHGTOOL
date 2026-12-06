"""GB/T 32151.34—2024 Appendix B Excel ingress adapter."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from types import MappingProxyType
from typing import Mapping
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from packages.application.catalog_parameter_queries import CatalogParameterQueries
from packages.core.decimal_policy import DecimalPolicy
from packages.core.models import AccountingPeriod, ElectricityAcquisitionMode, ElectricityAttribute
from packages.core.parameter_resolution import ElectricityConsumptionDetail, ParameterResolutionContext
from packages.core.workspace_contracts import AccountingUnitType
from packages.standards.carbon_material import (
    STANDARD_ID,
    CarbonMaterialInput,
    CarbonReportingData,
    EmissionSourceState,
    EmissionSourceStatus,
    ElectricityOutputLine,
    FGDInput,
    FuelInput,
    FuelPath,
    FumeIncinerationInput,
    HeatInput,
    ParameterValue,
    SOURCE_BAKING,
    SOURCE_CALCINATION,
    SOURCE_EXPORTED_ELECTRICITY,
    SOURCE_EXPORTED_HEAT,
    SOURCE_FGD,
    SOURCE_FUME,
    SOURCE_FUEL,
    SOURCE_GRAPHITIZATION,
    SOURCE_PURCHASED_ELECTRICITY,
    SOURCE_PURCHASED_HEAT,
)

from .ingress import (
    ImportMessage,
    UnitCalculationPreview,
    WorkbookCellReader,
    WorkbookFatalError,
    WorkbookImportPreview,
    WorkbookProvenance,
)
from .templates import ExcelTemplateService, template_capabilities
from .appendix_b_common import (
    _is_appendix_footer_row,
    _parameter_value,
    _stable_id,
)
from .appendix_b_external import parse_external
from .appendix_b_fgd import parse_fgd
from .appendix_b_fuels import parse_fuels
from .appendix_b_fumes import parse_fumes
from .appendix_b_heat import parse_heat
from .appendix_b_power import parse_power
from .appendix_b_processes import parse_processes


EXCEL_APPENDIX_B = "EXCEL_APPENDIX_B"
INGRESS_POLICY_ID = "GHGTOOL_EXCEL_APPENDIX_B_V2"
_SOURCE_IDS = (
    SOURCE_FUEL, SOURCE_CALCINATION, SOURCE_BAKING, SOURCE_GRAPHITIZATION,
    SOURCE_FUME, SOURCE_FGD, SOURCE_PURCHASED_ELECTRICITY,
    SOURCE_EXPORTED_ELECTRICITY, SOURCE_PURCHASED_HEAT, SOURCE_EXPORTED_HEAT,
)


@dataclass(frozen=True, slots=True)
class AppendixBImportContext:
    period: AccountingPeriod
    boundary_confirmed: bool
    enterprise_name: str | None = None
    enterprise_id: str | None = None
    region: str | None = None
    fuel_path_overrides: Mapping[str, FuelPath] = field(default_factory=dict)
    reporting_data: CarbonReportingData = CarbonReportingData()
    factor_source_overrides: frozenset[str] = frozenset()
    factor_library_confirmations: Mapping[str, str] = field(default_factory=dict)
    factor_source_references: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.period, AccountingPeriod):
            raise ValueError("必须明确选择有效核算期间。")
        if not isinstance(self.boundary_confirmed, bool):
            raise ValueError("必须明确确认核算边界状态。")
        for name in ("enterprise_name", "enterprise_id", "region"):
            value = getattr(self, name)
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError(f"{name} 不能是空白文字。")
            if value is not None:
                object.__setattr__(self, name, value.strip())
        if not isinstance(self.reporting_data, CarbonReportingData):
            raise ValueError("导入报告资料格式无效。")
        overrides = dict(self.fuel_path_overrides)
        for location, path in overrides.items():
            if not isinstance(location, str) or not re.fullmatch(r"B\.2!B\d+", location):
                raise ValueError("燃料单位选择必须按 B.2!B<行号> 精确指定。")
            if not isinstance(path, FuelPath):
                raise ValueError("燃料单位选择必须使用 FuelPath。")
        object.__setattr__(self, "fuel_path_overrides", MappingProxyType(overrides))
        sources = frozenset(self.factor_source_overrides)
        if any(not isinstance(location, str) or not re.fullmatch(r"B\.8!D\d+|B\.9!G\d+", location)
               for location in sources):
            raise ValueError("因子来源确认必须使用对应的附录 B 单元格地址。")
        object.__setattr__(self, "factor_source_overrides", sources)
        library = dict(self.factor_library_confirmations)
        references = dict(self.factor_source_references)
        for choices in (library, references):
            if any(not isinstance(location, str) or not re.fullmatch(r"B\.8!D\d+", location)
                   or not isinstance(text, str) or not text.strip() for location, text in choices.items()):
                raise ValueError("电力因子确认必须提供 B.8 对应单元格地址及有效内容。")
        if sources.intersection(library):
            raise ValueError("同一电力因子只能确认一种来源。")
        object.__setattr__(self, "factor_library_confirmations", MappingProxyType(library))
        object.__setattr__(self, "factor_source_references", MappingProxyType({
            key: value.strip() for key, value in references.items()
        }))



class AppendixBWorkbookImporter:
    """Convert one approved 9-sheet workbook into one canonical preview unit."""

    def __init__(self, *, preview_use_case, catalog_service,
                 template_service: ExcelTemplateService | None = None) -> None:
        self.policy = DecimalPolicy()
        self.preview_use_case = preview_use_case
        self.template_service = template_service or ExcelTemplateService.default()
        self.resolver = getattr(getattr(preview_use_case, "calculator", None), "parameter_resolver", None)
        self.queries = CatalogParameterQueries(catalog_service, self.resolver) if self.resolver else None
        try:
            repository = catalog_service.repository
            self.parameters = {p.parameter_id.lower(): p for p in repository.list_parameters()}
            self.sources = {source.source_id: source for source in repository.list_sources()}
        except (AttributeError, TypeError):
            self.parameters = {}
            self.sources = {}

    def import_preview(self, file_path: str | Path, *,
                       context: AppendixBImportContext) -> WorkbookImportPreview:
        if not isinstance(context, AppendixBImportContext):
            raise ValueError("必须提供 AppendixBImportContext，并明确核算期间和边界确认状态。")
        path = Path(file_path)
        try:
            content = path.read_bytes()
            canonical_path = str(path.resolve())
        except OSError as exc:
            raise WorkbookFatalError("无法读取所选 Excel 文件。") from exc
        digest = sha256(content).hexdigest()
        reader = WorkbookCellReader(content, workbook_sha256=digest, canonical_path=canonical_path)
        try:
            workbook = load_workbook(BytesIO(content), data_only=False)
        except (BadZipFile, InvalidFileException, OSError, ValueError) as exc:
            raise WorkbookFatalError("文件不是可读取的 Excel 工作簿，或内部结构已损坏。") from exc

        errors: list[ImportMessage] = []
        warnings: list[ImportMessage] = []
        involved: set[str] = set()
        fuels: list[FuelInput] = []
        processes: tuple[list, list, list] = ([], [], [])
        fumes: list[FumeIncinerationInput] = []
        fgd: list[FGDInput] = []
        fume_segments = []
        fume_ingress_valid = True
        purchased_power: list[ElectricityConsumptionDetail] = []
        exported_power: list[ElectricityOutputLine] = []
        purchased_heat: list[HeatInput] = []
        exported_heat: list[HeatInput] = []
        try:
            try:
                template_version = self.template_service.validate_structure(workbook, STANDARD_ID)
            except ValueError as exc:
                raise WorkbookFatalError(str(exc)) from exc
            unit_id = _stable_id("appendix-b-unit", digest)
            enterprise_id = context.enterprise_id or _stable_id("appendix-b-enterprise", digest)

            self._check_trailing_activity(workbook, reader, errors, warnings)
            parse_fuels(
                workbook, context, reader, errors, warnings, fuels, involved, unit_id,
                template_version=template_version, queries=self.queries,
                decimal_policy=self.policy, adopt_factor=self._parameter_value,
            )
            parse_processes(
                workbook, context, reader, errors, warnings, processes, involved, unit_id,
                template_version=template_version, resolve_default=self._default_factor,
                adopt_factor=self._parameter_value,
            )
            fume_ingress_valid = parse_fumes(
                workbook, context, reader, errors, warnings, fumes, involved, unit_id,
                segments=fume_segments, template_version=template_version, policy=self.policy,
            )
            parse_fgd(
                workbook, context, reader, errors, warnings, fgd, involved, unit_id,
                template_version=template_version, resolver=self.resolver, policy=self.policy,
                adopt_factor=self._parameter_value, template_service=self.template_service,
            )
            parse_power(
                workbook, context, reader, errors, warnings, purchased_power,
                exported_power, involved, unit_id, enterprise_id, queries=self.queries,
                parameters=self.parameters, resolver=self.resolver, resolve_default=self._default_factor,
                adopt_factor=self._parameter_value,
            )
            parse_heat(
                workbook, context, reader, errors, warnings, purchased_heat,
                exported_heat, involved, unit_id, template_version=template_version,
                resolve_default=self._default_factor,
            )

            external, other_activity, transport = self._parse_external(workbook, reader, errors, warnings, template_version)
            states = tuple(EmissionSourceState(
                source_id,
                EmissionSourceStatus.INVOLVED if source_id in involved else EmissionSourceStatus.NOT_INVOLVED,
            ) for source_id in _SOURCE_IDS)
            canonical = CarbonMaterialInput(
                input_id=_stable_id("appendix-b-input", digest),
                enterprise_id=enterprise_id,
                enterprise_name=context.enterprise_name,
                period=context.period,
                boundary_confirmed=context.boundary_confirmed,
                boundary_component_ids=(_stable_id("appendix-b-boundary", digest),),
                source_states=states,
                fuel_inputs=tuple(fuels),
                calcinations=tuple(processes[0]),
                bakings=tuple(processes[1]),
                graphitizations=tuple(processes[2]),
                fume_incinerations=tuple(fumes),
                fume_segments=tuple(fume_segments),
                fume_execution_version="FUME_V2" if template_capabilities(template_version).segmented_fume else "FUME_V1",
                fgd_units=tuple(fgd),
                electricity_details=tuple(purchased_power),
                exported_electricity=tuple(exported_power),
                purchased_heat=tuple(purchased_heat),
                exported_heat=tuple(exported_heat),
                reporting_data=context.reporting_data,
                external_co2=external,
                other_activity_present=other_activity,
                transport_present=transport,
            )
            if not fume_ingress_valid or any((message.location or "").startswith("B.6!") for message in errors):
                # An invalid interval cannot be represented as a valid typed segment.
                # Do not expose a partial Canonical that could be submitted directly.
                canonical = None
            imported_at = datetime.now(timezone.utc)
            calculation = (
                self.preview_use_case.calculate(canonical, calculated_at=imported_at)
                if not errors else None
            )
            if calculation is not None:
                for problem in getattr(calculation, "problems", ()):
                    level = getattr(getattr(problem, "level", None), "value", getattr(problem, "level", None))
                    code = getattr(problem, "code", "EXB01_CALCULATION_ISSUE")
                    external_amount_issue = code in {"CAR-VAL-EXTERNAL-CO2-INPUT", "CAR-VAL-EXTERNAL-CO2-PENDING"}
                    message = ImportMessage(
                        code=code,
                        message=getattr(problem, "message", "共享计算器返回了未说明的问题。"),
                        location="软件补充!B5" if external_amount_issue else None,
                        field_label="外部CO₂排放量" if external_amount_issue else None,
                    )
                    if str(level).upper() == "ERROR":
                        errors.append(message)
                    else:
                        warnings.append(message)
            template = self.template_service.get(STANDARD_ID)
            unit = UnitCalculationPreview(
                unit_id=unit_id,
                name=context.enterprise_name or path.stem or "附录B工作簿",
                unit_type=AccountingUnitType.WHOLE_SITE,
                input_value=canonical,
                calculation=calculation,
                errors=tuple(errors),
                warnings=tuple(warnings),
            )
            return WorkbookImportPreview(
                provenance=WorkbookProvenance(
                    workbook_sha256=digest,
                    template_id=template.template_id,
                    template_version=template_version,
                    standard_id=template.standard_id,
                    standard_version=template.standard_version,
                    ingress_policy_id=INGRESS_POLICY_ID,
                    imported_at=imported_at,
                    canonical_path=canonical_path,
                    source=EXCEL_APPENDIX_B,
                    # Freeze the verified master at ingress, never infer it at export.
                    template_master_sha256=template.sha256 if template_version == template.template_version else None,
                ),
                units=(unit,),
                warnings=tuple(warnings),
                numeric_evidence=tuple(reader.evidence),
            )
        finally:
            workbook.close()

    def _parameter_value(self, factor, reason: str, *, unit: str | None = None) -> ParameterValue:
        source = self.sources.get(getattr(factor, "source_id", None))
        source_version = getattr(source, "version", None)
        return _parameter_value(factor, reason, unit=unit, source_version=source_version)

    def _default_factor(self, parameter_id: str, period: AccountingPeriod, *,
                        subject_id: str | None = None, direction: str | None = None,
                        region: str | None = None,
                        electricity_attribute: ElectricityAttribute | None = None,
                        electricity_acquisition_mode: ElectricityAcquisitionMode | None = None):
        if self.resolver is None:
            return None
        parameter = self.parameters.get(parameter_id.lower())
        if parameter is None:
            return None
        ctx = ParameterResolutionContext(
            parameter_id=parameter.parameter_id,
            standard_id=STANDARD_ID,
            accounting_period=period,
            subject_id=subject_id or parameter.subject_id,
            region=region,
            parameter_type=parameter.parameter_type,
            electricity_attribute=electricity_attribute,
            electricity_acquisition_mode=electricity_acquisition_mode,
            emission_source_type=direction,
            extra_context=(("energy_direction", direction),) if direction else (),
        )
        try:
            resolved = self.resolver.resolve(ctx)
        except (AttributeError, TypeError, ValueError):
            return None
        return resolved.recommended.factor if not resolved.blocked and resolved.recommended else None

    _parse_external = staticmethod(parse_external)

    @staticmethod
    def _check_trailing_activity(workbook, reader, errors, warnings):
        numeric_columns = {
            "B.2":("BDFHIL" if workbook["B.2"]["M2"].value == "名称类型" else "BCEGH"), "B.3":("DE" if workbook["B.3"]["C3"].value == "实际名称" else "CD"),
            "B.4":("DE" if workbook["B.4"]["C3"].value == "实际名称" else "CD"),
            "B.5":("DE" if workbook["B.5"]["C3"].value == "实际名称" else "CD"),
            "B.6":("ABCDEFHIJKLM" if workbook["B.6"]["H2"].value == "排放源编号" else "ABCDEF"), "B.7":"BDEFH", "B.8":"CD", "B.9":"CDEFG",
        }
        for name in ("B.3", "B.4", "B.5"):
            if workbook[name]["I3"].value == "质量基准":
                numeric_columns[name] += "K"
        for name,columns in numeric_columns.items():
            sheet=workbook[name]
            footer=next((row for row in range(3,sheet.max_row+1)
                         if _is_appendix_footer_row(sheet,row)),None)
            if footer is None:
                continue
            for row in range(footer+1,sheet.max_row+1):
                if _is_appendix_footer_row(sheet,row):
                    continue
                for column in columns:
                    cell=sheet[f"{column}{row}"]
                    value=cell.value
                    if value is None or value=="":
                        continue
                    numeric = cell.data_type in {"n","f"} or (name=="B.6" and column in "HIJKLM")
                    if isinstance(value,str):
                        try:
                            Decimal(value.strip())
                            numeric=True
                        except (InvalidOperation,ValueError):
                            pass
                    if not numeric:
                        continue
                    location=f"{name}!{column}{row}"
                    reader.observe_unused(workbook,name,f"{column}{row}",warnings,
                                          field_label="表后活动数据",reason="活动数据位于表后说明区域，未纳入核算。")
                    errors.append(ImportMessage(
                        "EXB01_TRAILING_ACTIVITY","活动数据位于表后说明区域；请移到表内有效填写行，不能静默漏算。",
                        location,"活动数据位置",
                    ))
