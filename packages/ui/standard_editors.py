"""UI composition for registered standard editors; domain stays Qt-free."""
from .view_models import AppRoute


def _carbon_material_editor(runtime, standard_id, *, standard_version, **kwargs):
    from .carbon_material_page import CarbonMaterialAccountingPage
    calculator, formal, _preview = runtime.services(standard_id, standard_version)
    return CarbonMaterialAccountingPage(
        calculator=calculator,
        calculation_use_case=formal,
        standard_id=standard_id,
        standard_version=standard_version,
        **kwargs,
    )

def _enterprise_editor(runtime, standard_id, **kwargs):
    from .enterprise_page import EnterpriseAccountingPage
    return EnterpriseAccountingPage(runtime, standard_id, **kwargs)

STANDARD_EDITORS = {"carbon_material": _carbon_material_editor, "industry_enterprise": _enterprise_editor}


def _carbon_material_excel(adapter):
    from .carbon_material_excel import CarbonMaterialExcelPresentation

    return CarbonMaterialExcelPresentation(adapter)


STANDARD_EXCEL_PRESENTATIONS = {"carbon_material": _carbon_material_excel}


def create_excel_presentation(implementation, adapter):
    factory = STANDARD_EXCEL_PRESENTATIONS.get(implementation.editor_key)
    return factory(adapter) if factory is not None else None


def _carbon_material_project_route(workspace):
    if any(unit.canonical_input is not None for unit in workspace.units):
        return AppRoute.EXCEL_IMPORT
    return AppRoute.NEW_ACCOUNTING


STANDARD_PROJECT_ROUTES = {"carbon_material": _carbon_material_project_route}


def standard_project_route(implementation, workspace):
    route = STANDARD_PROJECT_ROUTES.get(implementation.editor_key)
    return route(workspace) if route is not None else AppRoute.NEW_ACCOUNTING


def _carbon_material_record():
    from .carbon_material_records import CarbonMaterialRecordPresentation

    return CarbonMaterialRecordPresentation()


STANDARD_RECORD_PRESENTATIONS = {"carbon_material": _carbon_material_record}


def record_presentation_for(registry, record):
    if not registry.supports(record.standard_id, record.standard_version):
        return None
    implementation = registry.require(record.standard_id, record.standard_version)
    factory = STANDARD_RECORD_PRESENTATIONS.get(implementation.editor_key)
    return factory() if factory is not None else None


def create_standard_editor(runtime, standard_id, *, standard_version=None, **kwargs):
    implementation = runtime.registry.require(standard_id, standard_version)
    factory = STANDARD_EDITORS.get(implementation.editor_key)
    if factory is None:
        raise ValueError("所选标准尚未配置核算界面。")
    return factory(runtime, standard_id, standard_version=implementation.version, **kwargs)
