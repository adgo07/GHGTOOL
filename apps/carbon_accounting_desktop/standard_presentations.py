"""Contributions used by the Windows carbon accounting product."""

from __future__ import annotations

from functools import partial

from packages.application.standard_profiles import BUILDING_GYPSUM_IDENTITY, CARBON_MATERIAL_IDENTITY

from packages.ui.standard_presentation import StandardPresentation
from packages.ui.view_models import AppRoute


def _carbon_material_accounting(runtime, standard_id, *, standard_version, route, calculation_use_case=None, **kwargs):
    from packages.ui.carbon_material_page import CarbonMaterialAccountingPage

    calculator, formal, _preview = runtime.services(standard_id, standard_version)
    return CarbonMaterialAccountingPage(
        calculator=calculator, calculation_use_case=formal, standard_id=standard_id,
        standard_version=standard_version, **kwargs,
    )


def _carbon_material_excel(runtime, standard_id, *, standard_version, route, **kwargs):
    from packages.ui.pages import ExcelImportPage

    return ExcelImportPage(
        standard_runtime=runtime, standard_id=standard_id, standard_version=standard_version,
        excel_presentation_factory=_carbon_material_excel_preview, **kwargs,
    )


def _carbon_material_excel_preview(adapter):
    from packages.ui.carbon_material_excel import CarbonMaterialExcelPresentation

    return CarbonMaterialExcelPresentation(adapter)


def _carbon_material_project_route(workspace):
    if any(unit.canonical_input is not None for unit in workspace.units):
        return AppRoute.EXCEL_IMPORT
    return AppRoute.NEW_ACCOUNTING


def _carbon_material_record():
    from packages.ui.carbon_material_records import CarbonMaterialRecordPresentation

    return CarbonMaterialRecordPresentation()


def _enterprise_page(runtime, standard_id, **kwargs):
    from packages.ui.enterprise_page import EnterpriseAccountingPage

    return EnterpriseAccountingPage(runtime, standard_id, **kwargs)


def _enterprise_project_label(project):
    from packages.ui.enterprise_page import annual_project_label

    return annual_project_label(project)


def _enterprise_trial_formulas(standard_id):
    from packages.application.industry_review import formulas_for

    return formulas_for(standard_id)


_CARBON_MATERIAL = StandardPresentation(
    accounting_page=_carbon_material_accounting, excel_page=_carbon_material_excel,
    record_view=_carbon_material_record, project_route=_carbon_material_project_route,
    requirements=(
        "化石燃料、煅烧、焙烧／炭化、石墨化、烟气治理、购入／输出电力与热力。",
        "填报活动量及取值依据。缺省排放因子按适用的已核验国家库条目取值。",
        "使用已实现的行业核算流程，并由冻结记录生成标准专属报告。",
    ),
)


def _has_enterprise_presentation(identity):
    if identity == BUILDING_GYPSUM_IDENTITY:
        return True
    from packages.application.enterprise_registry import INDUSTRIES

    standard_id, version = identity
    return standard_id in INDUSTRIES and version == standard_id.rsplit("_", 1)[-1]


def desktop_standard_presentations(registry):
    """Assemble the desktop presentations for the standards in this product."""

    from packages.ui.industry_scope import INDUSTRY_SCOPE

    presentations = {}
    for implementation in registry.implementations:
        if implementation.identity == CARBON_MATERIAL_IDENTITY:
            presentation = _CARBON_MATERIAL
        elif _has_enterprise_presentation(implementation.identity):
            presentation = StandardPresentation(
                accounting_page=_enterprise_page, excel_page=_enterprise_page,
                trial_formulas=partial(_enterprise_trial_formulas, implementation.standard_id),
                project_label=_enterprise_project_label,
                requirements=INDUSTRY_SCOPE[implementation.identity][2:],
                testing=True,
            )
        else:
            continue
        presentations[implementation.identity] = presentation
    return presentations
