"""Persistence adapters for the canonical catalog and isolated databases."""

from packages.standards.catalog import EmptyCatalogRepository

from .catalog_repository import CatalogRepositoryError, SQLiteCatalogRepository
from .records_repository import AuditEntry, RecordRepositoryError, SQLiteRecordRepository
from .projects_repository import ProjectWorkspaceRepositoryError, SQLiteProjectWorkspaceRepository
from .settings_repository import SQLiteSettingsRepository, SettingsRepositoryError
from .catalog_builder import build_all_databases, build_catalog_database
from .in_memory_records import InMemoryRecordRepository
from .sqlite import MigrationError, MigrationRunner, initialize_database

__all__ = [
    "AuditEntry",
    "CatalogRepositoryError",
    "EmptyCatalogRepository",
    "InMemoryRecordRepository",
    "MigrationError",
    "MigrationRunner",
    "RecordRepositoryError",
    "ProjectWorkspaceRepositoryError",
    "SQLiteCatalogRepository",
    "SQLiteRecordRepository",
    "SQLiteProjectWorkspaceRepository",
    "SQLiteSettingsRepository",
    "SettingsRepositoryError",
    "build_all_databases",
    "build_catalog_database",
    "initialize_database",
]
