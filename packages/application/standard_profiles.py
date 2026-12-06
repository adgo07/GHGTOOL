"""Application composition for the full desktop product and independent standards."""
from dataclasses import replace

from .standard_registry import StandardRegistry


CARBON_MATERIAL_IDENTITY = ("gbt_32151_34_2024", "2024")
BUILDING_GYPSUM_IDENTITY = ("gbt_32151_39_2025", "2025")


def standard_registry_for_profile(
    profile: str, *, carbon_excel_factory=None, enterprise_excel_factory=None,
) -> StandardRegistry:
    """Compose only the implementation(s) selected by a local product host."""
    if profile in ("full", "carbon-material"):
        from .carbon_material_implementation import CARBON_MATERIAL_IMPLEMENTATION

        carbon = CARBON_MATERIAL_IMPLEMENTATION
        if carbon_excel_factory is not None:
            carbon = replace(carbon, excel_factory=carbon_excel_factory)
        if profile == "carbon-material":
            return StandardRegistry((carbon,))

        from .enterprise_registry import enterprise_implementations

        return StandardRegistry(
            (carbon, *enterprise_implementations(excel_factory=enterprise_excel_factory)),
            preferred_identity=carbon.identity,
        )
    if profile == "building-gypsum":
        from .building_gypsum_implementation import BUILDING_GYPSUM_IMPLEMENTATION, building_gypsum_implementation

        gypsum = (
            BUILDING_GYPSUM_IMPLEMENTATION if enterprise_excel_factory is None
            else building_gypsum_implementation(excel_factory=enterprise_excel_factory)
        )
        return StandardRegistry((gypsum,))
    raise ValueError("所选产品配置不存在。")


def default_standard_registry() -> StandardRegistry:
    return standard_registry_for_profile("full")
