"""Carbon-accounting product configuration for the shared G04 shell."""

from __future__ import annotations

from packages.application import (
    resolve_formal_record_repository,
    CatalogQueryService,
    ProjectWorkspaceService,
)
from packages.application.formal_accounting import FormalCalculation
from packages.application.standard_profiles import (
    BUILDING_GYPSUM_IDENTITY,
    CARBON_MATERIAL_IDENTITY,
    standard_registry_for_profile,
)
from packages.application.standard_registry import StandardRuntime
from packages.persistence.catalog_queries_factory import create_catalog_query_service
from packages.core.repositories import RecordRepository

from .config import AppConfig
from packages.ui.shell import AppShell
from packages.ui.desktop_standard_presentations import desktop_standard_presentations, preferred_source_id
from packages.ui.export_location import ExportLocationService
from packages.ui.standard_presentation import StandardPresentations
from packages.ui.view_models import AppRoute, NavigationItemViewModel, ShellViewModel


DEFAULT_STANDARD_IDENTITIES = {
    "full": CARBON_MATERIAL_IDENTITY,
    "carbon-material": CARBON_MATERIAL_IDENTITY,
    "building-gypsum": BUILDING_GYPSUM_IDENTITY,
}


def carbon_accounting_view_model() -> ShellViewModel:
    """Return the stable shell model; catalog data is queried separately."""

    return ShellViewModel(
        product_name="温室气体排放核算软件",
        home_title="温室气体排放核算",
        home_description="查看标准资料，按已开放的标准开展核算",
        navigation=(
            NavigationItemViewModel(AppRoute.HOME, "首页", "home"),
            NavigationItemViewModel(AppRoute.STANDARDS, "标准库", "standards"),
            NavigationItemViewModel(AppRoute.NEW_ACCOUNTING, "新建核算", "new"),
            NavigationItemViewModel(
                AppRoute.EXCEL_IMPORT,
                "表格导入",
                "excel",
            ),
            NavigationItemViewModel(AppRoute.RECORDS, "核算记录", "records"),
            NavigationItemViewModel(AppRoute.FACTORS, "参数与因子库", "factors"),
            NavigationItemViewModel(AppRoute.SETTINGS, "设置", "settings"),
        ),
    )


def create_shell(
    config: AppConfig,
    catalog_service: CatalogQueryService | None = None,
    record_repository: RecordRepository | None = None,
    project_service: ProjectWorkspaceService | None = None,
    calculation_use_case: FormalCalculation | None = None,
    standard_runtime: StandardRuntime | None = None,
    export_location_service: ExportLocationService | None = None,
    *,
    standard_presentations: StandardPresentations | None = None,
    default_standard_identity: tuple[str, str] | None = None,
) -> AppShell:
    """Build the product shell from services composed by the desktop entry point."""

    record_repository = resolve_formal_record_repository(calculation_use_case, record_repository)
    registry = (
        standard_runtime.registry if standard_runtime is not None
        else standard_registry_for_profile(config.standard_profile)
    )
    catalog = catalog_service or create_catalog_query_service(
        config.resolved_catalog_database(), standard_registry=registry,
    )
    runtime = standard_runtime or StandardRuntime(catalog, record_repository, calculation_use_case, registry=registry)
    if standard_presentations is None:
        standard_presentations = desktop_standard_presentations(registry)
    if default_standard_identity is None:
        preferred = DEFAULT_STANDARD_IDENTITIES[config.standard_profile]
        default_standard_identity = preferred if preferred in standard_presentations else registry.preferred_identity

    return AppShell(
        carbon_accounting_view_model(),
        logo_path=config.logo_path(),
        icon_directory=config.icons_directory(),
        catalog_service=catalog,
        record_repository=record_repository,
        project_service=project_service,
        calculation_use_case=calculation_use_case,
        standard_runtime=runtime,
        export_location_service=export_location_service,
        standard_presentations=standard_presentations,
        default_standard_identity=default_standard_identity,
        preferred_reference_source_id=preferred_source_id(default_standard_identity, standard_presentations),
    )
