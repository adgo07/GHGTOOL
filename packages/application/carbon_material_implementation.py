"""Carbon-material services registered for local dispatch."""
from .standard_registry import (
    DESKTOP_PROJECT_CAPABILITIES,
    OfflineCapability,
    OfflineEdition,
    StandardImplementation,
)

def create_calculator(catalog):
    from .carbon_accounting import create_g06_parameter_resolver
    from packages.standards.carbon_material import CarbonMaterialCalculator
    return CarbonMaterialCalculator(
        parameter_resolver=create_g06_parameter_resolver(catalog.repository),
        standard_version=catalog.standard_version("gbt_32151_34_2024") or "2024",
        standard_implementation_date=catalog.standard_implementation_date("gbt_32151_34_2024"),
        reference_data_identity_provider=catalog.reference_data_identity,
    )

def create_report(*args, **kwargs):
    from .reporting.carbon_material_model import _build_carbon_material_report_model
    return _build_carbon_material_report_model(*args, **kwargs)

def accepts_input(value):
    from packages.standards.carbon_material import CarbonMaterialInput
    return isinstance(value,CarbonMaterialInput)


def input_codec():
    from . import carbon_material_input_codec
    return carbon_material_input_codec


def _workbook(catalog, preview):
    from .legacy_excel_factories import carbon_excel_type

    return carbon_excel_type()(catalog, preview)


CARBON_MATERIAL_IMPLEMENTATION = StandardImplementation(
    standard_id="gbt_32151_34_2024", version="2024", title="GB/T 32151.34—2024", editor_key="carbon_material",
    calculator_factory=create_calculator, excel_factory=_workbook, report_factory=create_report, accepts_input=accepts_input, input_codec_factory=input_codec,
    draft_versions=(1,),
    offline_capabilities=((OfflineEdition.DESKTOP_FULL, DESKTOP_PROJECT_CAPABILITIES | {OfflineCapability.DRAFT}),),
)


def __getattr__(name):
    if name == "CarbonMaterialExcel":
        from .legacy_excel_factories import carbon_excel_type
        return carbon_excel_type()
    raise AttributeError(name)
