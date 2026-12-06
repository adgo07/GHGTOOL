"""Annual implementations explicitly enabled in the full desktop product."""
from importlib import import_module

from packages.standards.remaining_industries import REMAINING_TITLES

from .enterprise_accounting import create_enterprise_implementation
from .building_gypsum_implementation import BUILDING_GYPSUM_IMPLEMENTATION, building_gypsum_implementation


# The catalog supplies metadata. This table binds each implemented edition to
# executable behavior; release builds use the same table for dynamic imports.
INDUSTRIES = {
    "gbt_32151_11_2026": ("煤炭生产企业","industry_coal_enterprise","calculate_coal_enterprise"),
    "gbt_32151_10_2023": ("化工生产企业","industry_chemical_enterprise","calculate_chemical_enterprise"),
    "gbt_32151_15_2023": ("石油化工企业","industry_refinery_enterprise","calculate_refinery_enterprise"),
    "gbt_32151_16_2023": ("石油天然气生产企业","industry_upstream_enterprise","calculate_upstream_enterprise"),
    "gbt_32151_2_2015": ("电网企业", "grid_enterprise", "calculate_grid_enterprise"),
    "gbt_32151_1_2015": ("发电企业", "industry_power_enterprise", "calculate_power_enterprise"),
    "gbt_32151_27_2024": ("陆上交通运输企业", "industry_transport_enterprise", "calculate_transport_enterprise"),
}
for part, title in ((21,"铸造企业"),(22,"畜禽养殖企业"),(23,"种植业机构"),(25,"食品、烟草及酒、饮料和精制茶企业")):
    INDUSTRIES[f"gbt_32151_{part}_2024"]=(title,"industry_primary_enterprises","calculate_enterprise")
for part, year, title in ((4,2026,"铝冶炼企业"),(5,2026,"钢铁生产企业"),(13,2023,"独立焦化企业"),(41,2024,"工业硅生产企业"),(7,2023,"平板玻璃生产企业"),(8,2023,"水泥生产企业")):
    INDUSTRIES[f"gbt_32151_{part}_{year}"]=(title,"industry_existing_enterprises","calculate_enterprise")

INDUSTRIES.update({sid: (title, "remaining_enterprise", "calculate_enterprise")
                   for sid, title in REMAINING_TITLES.items()})

INDUSTRIES[BUILDING_GYPSUM_IMPLEMENTATION.standard_id] = ("建筑石膏生产企业", "building_gypsum", "calculate_enterprise")


def industry_module(standard_id):
    module = import_module("packages.standards." + INDUSTRIES[standard_id][1])
    return module.ENTERPRISES[standard_id] if hasattr(module, "ENTERPRISES") else module


def enterprise_implementations(*, excel_factory=None):
    gypsum = (
        BUILDING_GYPSUM_IMPLEMENTATION if excel_factory is None
        else building_gypsum_implementation(excel_factory=excel_factory)
    )
    return tuple(
        gypsum if standard_id == gypsum.standard_id
        else create_enterprise_implementation(
            standard_id, title, lambda sid=standard_id: industry_module(sid), method,
            excel_factory=excel_factory,
        )
        for standard_id, (title, _, method) in INDUSTRIES.items()
    )
