"""Wire local desktop services to their file format adapters."""

from packages.application.catalog_queries import CatalogQueryService
from packages.application.formal_accounting import FormalCalculation
from packages.application.project_payload_codec import ProjectPayloadCodec
from packages.application.project_workspaces import ProjectWorkspaceService
from packages.application.standard_profiles import standard_registry_for_profile
from packages.application.standard_registry import StandardRegistry, StandardRuntime
from packages.core.repositories import RecordRepository
from packages.persistence.catalog_queries_factory import open_catalog_repository
from packages.persistence.projects_repository import SQLiteProjectWorkspaceRepository

from .config import AppConfig


def _carbon_excel(catalog, preview):
    from packages.excel.carbon_material_adapter import CarbonMaterialExcel

    return CarbonMaterialExcel(catalog, preview)


def _enterprise_excel(standard_id, implementation, catalog, preview):
    from packages.excel.enterprise_workbook import EnterpriseWorkbookAdapter

    return EnterpriseWorkbookAdapter(standard_id, preview, implementation=implementation)


def desktop_standard_registry(profile: str) -> StandardRegistry:
    return standard_registry_for_profile(
        profile, carbon_excel_factory=_carbon_excel, enterprise_excel_factory=_enterprise_excel,
    )


def desktop_runtime(
    config: AppConfig,
    record_repository: RecordRepository | None,
    calculation_use_case: FormalCalculation | None,
    *,
    catalog_service: CatalogQueryService | None = None,
    registry: StandardRegistry | None = None,
) -> StandardRuntime:
    selected_registry = registry if registry is not None else desktop_standard_registry(config.standard_profile)
    catalog = catalog_service or CatalogQueryService(
        open_catalog_repository(config.resolved_catalog_database()), standard_registry=selected_registry,
    )
    return StandardRuntime(catalog, record_repository, calculation_use_case, registry=selected_registry)


def desktop_project_service(config: AppConfig, registry: StandardRegistry) -> ProjectWorkspaceService:
    return ProjectWorkspaceService(
        SQLiteProjectWorkspaceRepository(
            config.resolved_projects_database(),
            codec=ProjectPayloadCodec(registry),
            app_version=config.app_version,
        )
    )
