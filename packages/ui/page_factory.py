"""Construct a desktop page for a navigation route."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QWidget

from packages.application.catalog_queries import CatalogQueryService
from packages.application.formal_accounting import FormalCalculation
from packages.application.standard_registry import OfflineCapability
from packages.core.repositories import RecordRepository

from .page_base import Navigate
from .standard_presentation import StandardPresentations
from .view_models import AppRoute, ShellViewModel


def create_page(
    route: AppRoute,
    view_model: ShellViewModel,
    navigate: Navigate,
    parent: QWidget | None = None,
    catalog_service: CatalogQueryService | None = None,
    record_repository: RecordRepository | None = None,
    project_service=None,
    calculation_use_case: FormalCalculation | None = None,
    logo_path: Path | None = None,
    icon_directory: Path | None = None,
    standard_runtime=None,
    standard_id: str | None = None,
    standard_version: str | None = None,
    standard_presentations: StandardPresentations | None = None,
) -> QWidget:
    """Create exactly one page for a validated public route."""

    if route is AppRoute.HOME:
        from .home_page import HomePage

        return HomePage(
            view_model,
            navigate,
            parent,
            record_repository=record_repository,
            project_service=project_service,
            logo_path=logo_path,
            icon_directory=icon_directory,
        )
    if route in (AppRoute.NEW_ACCOUNTING, AppRoute.EXCEL_IMPORT):
        catalog = catalog_service or CatalogQueryService.empty()
        if standard_runtime is None or standard_presentations is None:
            raise ValueError("核算页面需要已装配的核算标准及界面。")
        runtime = standard_runtime
        implementation = runtime.registry.require(standard_id or runtime.registry.default_standard_id, standard_version)
        presentation = standard_presentations.get(implementation.identity)
        factory = presentation.page_factory(route) if presentation is not None else None
        capability = OfflineCapability.EXCEL if route is AppRoute.EXCEL_IMPORT else OfflineCapability.PREVIEW
        if factory is None or not runtime.supports(*implementation.identity, capability):
            raise ValueError("所选标准尚未配置此核算界面。")
        return factory(
            runtime, implementation.standard_id, standard_version=implementation.version, route=route,
            parent=parent, project_service=project_service, catalog_service=catalog,
            record_repository=record_repository, calculation_use_case=calculation_use_case,
            **({"presentation": presentation} if presentation.testing else {}),
        )
    if route is AppRoute.STANDARDS:
        from .standard_library_page import StandardLibraryPage

        return StandardLibraryPage(catalog_service or CatalogQueryService.empty(), navigate, parent,
                                   standard_registry=getattr(standard_runtime, "registry", None),
                                   standard_presentations=standard_presentations)
    if route is AppRoute.FACTORS:
        from .factor_library_page import ParameterFactorLibraryPage

        return ParameterFactorLibraryPage(
            catalog_service or CatalogQueryService.empty(), navigate, parent,
        )
    if route is AppRoute.RECORDS:
        from .record_library_page import RecordLibraryPage

        return RecordLibraryPage(
            record_repository, parent, project_service=project_service, navigate=navigate,
            catalog_service=catalog_service,
            standard_registry=getattr(standard_runtime, "registry", None),
            standard_presentations=standard_presentations,
        )
    if route is AppRoute.SETTINGS:
        from .settings_page import SettingsPage

        return SettingsPage(view_model, parent)

    raise ValueError(f"unsupported route: {route!r}")
