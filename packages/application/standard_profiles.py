"""Application composition for the full desktop product and independent standards."""
from .standard_registry import StandardRegistry


CARBON_MATERIAL_IDENTITY = ("gbt_32151_34_2024", "2024")
BUILDING_GYPSUM_IDENTITY = ("gbt_32151_39_2025", "2025")


def standard_registry_for_profile(profile: str) -> StandardRegistry:
    """Compose only the implementation(s) selected by a local product host."""
    if profile == "full":
        return default_standard_registry()
    if profile == "carbon-material":
        from .carbon_material_implementation import CARBON_MATERIAL_IMPLEMENTATION
        return StandardRegistry((CARBON_MATERIAL_IMPLEMENTATION,))
    if profile == "building-gypsum":
        from .building_gypsum_implementation import BUILDING_GYPSUM_IMPLEMENTATION
        return StandardRegistry((BUILDING_GYPSUM_IMPLEMENTATION,))
    raise ValueError("所选产品配置不存在。")


def default_standard_registry() -> StandardRegistry:
    from .carbon_material_implementation import CARBON_MATERIAL_IMPLEMENTATION

    from .enterprise_registry import enterprise_implementations

    return StandardRegistry(
        (CARBON_MATERIAL_IMPLEMENTATION, *enterprise_implementations()),
        preferred_identity=CARBON_MATERIAL_IMPLEMENTATION.identity,
    )
