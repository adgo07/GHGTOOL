"""Application-edge configuration for the G04 desktop shell.

This module only defines application-level settings. Business data and database
configuration stay outside the public shell and are passed to the application
query service.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

from .release_info import APP_NAME, CORE_VERSION, DATA_SUBDIRECTORY, LOG_SUBDIRECTORY, local_app_data


@dataclass(frozen=True, slots=True)
class AppConfig:
    """Immutable configuration needed by the desktop shell and catalog view."""

    app_name: str = APP_NAME
    app_version: str = CORE_VERSION
    log_directory: Path | None = None
    catalog_database: Path | None = None
    records_database: Path | None = None
    projects_database: Path | None = None
    logo_resource: str = "branding/qingzhou_logo.png"
    user_database: Path | None = None
    standard_profile: str = "full"

    def resolved_log_directory(self) -> Path:
        """Return the Windows per-user log directory without creating it."""

        if self.log_directory is not None:
            return self.log_directory

        return local_app_data().joinpath(*LOG_SUBDIRECTORY)

    def logo_path(self) -> Path:
        """Resolve the packaged brand image copied during G00."""

        resource_parts = tuple(part for part in self.logo_resource.split("/") if part)
        return Path(files("resources").joinpath(*resource_parts))

    def resolved_catalog_database(self) -> Path:
        """Resolve the read-only catalog in source and standalone runtimes."""

        if self.catalog_database is not None:
            return self.catalog_database

        if getattr(sys, "frozen", False):
            bundle_root = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
            bundled_path = bundle_root / "databases" / "catalog.sqlite"
            if bundled_path.exists():
                return bundled_path
            return Path(sys.executable).resolve().parent / "databases" / "catalog.sqlite"

        return Path(__file__).resolve().parents[2] / "build" / "databases" / "catalog.sqlite"

    def resolved_records_database(self) -> Path:
        """Resolve the per-user records store without creating it."""

        if self.records_database is not None:
            return self.records_database

        return local_app_data().joinpath(*DATA_SUBDIRECTORY, "records.sqlite")

    def resolved_projects_database(self) -> Path:
        """Resolve mutable saved projects separately from immutable records."""

        if self.projects_database is not None:
            return self.projects_database

        return local_app_data().joinpath(*DATA_SUBDIRECTORY, "projects.sqlite")

    def resolved_user_database(self) -> Path:
        """Resolve the existing per-user settings store without creating it."""

        if self.user_database is not None:
            return self.user_database

        return local_app_data().joinpath(*DATA_SUBDIRECTORY, "user.sqlite")

    def icons_directory(self) -> Path:
        """Resolve the shared SVG navigation icon directory."""

        return Path(files("resources").joinpath("icons"))
