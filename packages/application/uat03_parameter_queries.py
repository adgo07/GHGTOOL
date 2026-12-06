"""Compatibility imports for the original carbon catalog parameter queries."""

from .catalog_parameter_queries import (
    CatalogFactorOption as UAT03FactorOption,
    CatalogFuelDefaults as UAT03FuelDefaults,
    CatalogFuelOption as UAT03FuelOption,
    CatalogParameterQueries as UAT03ParameterQueries,
    CatalogResolvedFactor as UAT03ResolvedFactor,
)

__all__ = [
    "UAT03FactorOption",
    "UAT03FuelDefaults",
    "UAT03FuelOption",
    "UAT03ParameterQueries",
    "UAT03ResolvedFactor",
]
