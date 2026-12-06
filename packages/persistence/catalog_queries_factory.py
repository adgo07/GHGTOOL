"""Infrastructure composition for read-only catalog query services."""

from __future__ import annotations

from pathlib import Path

from packages.persistence.catalog_repository import CatalogRepositoryError, SQLiteCatalogRepository
from packages.standards.catalog import EmptyCatalogRepository


def open_catalog_repository(path: str | Path | None):
    """Open the optional local catalog, returning an empty catalog if unavailable."""
    if path is None:
        return EmptyCatalogRepository()
    try:
        return SQLiteCatalogRepository(path)
    except CatalogRepositoryError:
        return EmptyCatalogRepository()


def create_catalog_query_service(path: str | Path | None, *, standard_registry=None):
    """Keep the original standalone catalog query factory available."""
    from ._legacy_factories import legacy_catalog_query_service

    return legacy_catalog_query_service(open_catalog_repository(path), standard_registry)


__all__ = ["create_catalog_query_service"]
