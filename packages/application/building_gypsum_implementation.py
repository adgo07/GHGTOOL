"""Application registration for GB/T 32151.39—2025."""
from packages.standards.building_gypsum import BUILDING_GYPSUM_ID, BUILDING_GYPSUM_TITLE, ENTERPRISE

from .enterprise_accounting import create_enterprise_implementation


def _implementation():
    return ENTERPRISE


BUILDING_GYPSUM_IMPLEMENTATION = create_enterprise_implementation(
    BUILDING_GYPSUM_ID, BUILDING_GYPSUM_TITLE, _implementation,
)
