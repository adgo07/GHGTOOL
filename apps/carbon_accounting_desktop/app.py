"""G04 public desktop shell for the carbon-accounting application."""

from __future__ import annotations

from packages.ui.dialogs import MessageBox as QMessageBox

import argparse
import sys
from collections.abc import Sequence

from PySide6.QtGui import QCloseEvent, QFont
from PySide6.QtWidgets import QApplication, QMainWindow

from packages.application import (
    resolve_formal_record_repository,
    CatalogQueryService,
    ProjectWorkspaceService,
)
from packages.persistence.catalog_queries_factory import create_catalog_query_service
from packages.application.formal_accounting import FormalCalculation
from packages.application.standard_profiles import standard_registry_for_profile
from packages.application.standard_registry import StandardRegistry, StandardRuntime
from packages.core.repositories import RecordRepository
from packages.persistence import (
    MigrationError,
    ProjectWorkspaceRepositoryError,
    RecordRepositoryError,
    SQLiteProjectWorkspaceRepository,
    SQLiteRecordRepository,
    SQLiteSettingsRepository,
    SettingsRepositoryError,
)
from .config import AppConfig
from .logging_config import configure_logging
from .product import DEFAULT_STANDARD_IDENTITIES, create_shell
from packages.ui.design_tokens import application_stylesheet
from packages.ui.window_geometry import WindowGeometry
from packages.ui.export_location import ExportLocationService
from packages.ui.standard_presentation import StandardPresentations
from packages.ui.chinese import initialize_chinese, report_chinese_failure


class CarbonAccountingMainWindow(QMainWindow):
    """Main window that asks how to handle unsaved project state before closing."""

    def closeEvent(self, event: QCloseEvent) -> None:  # type: ignore[override]
        shell = self.centralWidget()
        confirm = getattr(shell, "confirm_before_close", None)
        if callable(confirm) and not confirm():
            event.ignore()
            return
        self.window_geometry.save()
        event.accept()

    def showEvent(self, event):
        super().showEvent(event)
        self.window_geometry.shown()


def create_main_window(
    config: AppConfig | None = None,
    catalog_service: CatalogQueryService | None = None,
    record_repository: RecordRepository | None = None,
    project_service: ProjectWorkspaceService | None = None,
    calculation_use_case: FormalCalculation | None = None,
    export_location_service: ExportLocationService | None = None,
    *,
    standard_registry: StandardRegistry | None = None,
    standard_presentations: StandardPresentations | None = None,
    default_standard_identity: tuple[str, str] | None = None,
) -> QMainWindow:
    """Create the desktop shell and compose its formal calculation workflow."""

    application = QApplication.instance()
    if application is not None:
        initialize_chinese(application)
    app_config = config or AppConfig()
    registry = standard_registry
    if registry is None and project_service is not None and app_config.standard_profile == "full":
        registry = getattr(getattr(project_service, "repository", None), "standard_registry", None)
    registry = registry or standard_registry_for_profile(app_config.standard_profile)
    catalog = catalog_service or create_catalog_query_service(
        app_config.resolved_catalog_database(), standard_registry=registry
    )
    records = resolve_formal_record_repository(calculation_use_case, record_repository)
    if records is None:
        records = SQLiteRecordRepository(
            app_config.resolved_records_database(),
            app_version=app_config.app_version,
        )

    runtime = StandardRuntime(catalog, records, calculation_use_case, registry=registry)

    window = CarbonAccountingMainWindow()
    window.setObjectName("mainWindow")
    window.setWindowTitle(app_config.app_name)
    window.setStyleSheet(application_stylesheet())
    window.setFont(QFont("Microsoft YaHei UI", 10))
    shared_export_location = export_location_service or ExportLocationService()
    window.export_location_service = shared_export_location
    window.window_geometry = WindowGeometry(window, shared_export_location.settings_repository)
    window.setCentralWidget(create_shell(
        app_config,
        catalog_service=catalog,
        record_repository=records,
        project_service=project_service,
        calculation_use_case=calculation_use_case,
        standard_runtime=runtime,
        export_location_service=shared_export_location,
        standard_presentations=standard_presentations,
        default_standard_identity=default_standard_identity,
    ))
    return window


def main(argv: Sequence[str] | None = None, *, built_standard_profile: str | None = None) -> int:
    """Start the desktop application and return Qt's exit code."""

    qt_args = list(argv) if argv is not None else sys.argv
    parser = argparse.ArgumentParser(description="青舟温室气体排放核算软件")
    parser.add_argument(
        "--standard-profile",
        choices=(built_standard_profile,) if built_standard_profile else tuple(DEFAULT_STANDARD_IDENTITIES),
        default=built_standard_profile or "full",
        help="选择已装配的核算标准组合",
    )
    args, forwarded = parser.parse_known_args(qt_args[1:])
    application = QApplication([qt_args[0], *forwarded] if qt_args else forwarded)
    initialize_chinese(application)
    config = AppConfig(standard_profile=args.standard_profile)
    try:
        logger = configure_logging(config.resolved_log_directory(), config.app_version)
    except OSError:
        QMessageBox.critical(
            None,
            "应用日志无法打开",
            "应用日志无法创建或写入。核算记录和项目数据尚未打开。\n\n"
            "请检查日志文件夹是否可写，或关闭可能占用日志文件的程序后重试。",
        )
        return 1
    report_chinese_failure(application, logger)
    registry = standard_registry_for_profile(config.standard_profile)
    try:
        record_repository = SQLiteRecordRepository(
            config.resolved_records_database(),
            app_version=config.app_version,
        )
    except (MigrationError, OSError, RecordRepositoryError) as exc:
        logger.event(
            "records_database_initialization_failed",
            component="record_store",
            outcome="failed",
            error_type="migration_error" if isinstance(exc, MigrationError) else "filesystem_error",
        )
        QMessageBox.critical(
            None,
            "核算记录数据无法打开",
            "核算记录数据库无法创建或安全迁移。请检查记录数据文件后重试。",
        )
        logger.close()
        return 1
    try:
        project_service = ProjectWorkspaceService(
            SQLiteProjectWorkspaceRepository(
                config.resolved_projects_database(),
                standard_registry=registry,
                app_version=config.app_version,
            )
        )
    except (MigrationError, OSError, ProjectWorkspaceRepositoryError) as exc:
        logger.event(
            "projects_database_initialization_failed",
            component="project_store",
            outcome="failed",
            error_type="migration_error" if isinstance(exc, MigrationError) else "filesystem_error",
        )
        QMessageBox.critical(
            None,
            "核算项目数据无法打开",
            "项目数据文件无法创建或安全迁移。核算记录数据库未被修改。请检查项目数据文件后重试。",
        )
        logger.close()
        return 1
    try:
        settings_repository = SQLiteSettingsRepository(
            config.resolved_user_database(),
            app_version=config.app_version,
        )
        export_location_service = ExportLocationService(settings_repository)
    except (MigrationError, OSError, SettingsRepositoryError):
        logger.event(
            "user_settings_database_initialization_failed",
            component="user_settings_store",
            outcome="failed",
            error_type="migration_or_filesystem_error",
        )
        QMessageBox.warning(
            None,
            "用户设置无法保存",
            "用户设置数据库无法创建或安全迁移。导出仍可使用系统文档文件夹，"
            "但更改统一导出文件夹的设置暂不可用。请检查用户设置文件后重试。",
        )
        export_location_service = ExportLocationService()
    window = create_main_window(
        config,
        standard_registry=registry,
        record_repository=record_repository,
        project_service=project_service,
        export_location_service=export_location_service,
    )
    window.show()
    logger.event("application_started", component="desktop_app", outcome="started")
    exit_code = application.exec()
    logger.event("application_exited", component="desktop_app", outcome="normal")
    logger.close()
    return exit_code
