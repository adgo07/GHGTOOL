"""GB/T 32151.39—2025 建筑石膏生产企业年度核算与分项试算。"""
from .industry_additive_enterprise import AdditiveEnterprise
from .industry_annual_energy import building_energy_only
from .industry_reported_items import upstream


BUILDING_GYPSUM_ID = "gbt_32151_39_2025"
BUILDING_GYPSUM_TITLE = "建筑石膏生产企业"
FORMULAS = building_energy_only(exports=False)
POSTINGS = {
    "fuel_mass": "fuel",
    "fuel_gas": "fuel",
    "power_in": "power_in",
    "heat_in": "heat_in",
}
ENTERPRISE = AdditiveEnterprise(
    BUILDING_GYPSUM_ID, BUILDING_GYPSUM_TITLE, FORMULAS, POSTINGS, reported_exports=True,
    disclosures=(upstream("5.1.4、8.6"),),
)

calculate_enterprise = ENTERPRISE.calculate_enterprise
prepare_enterprise = ENTERPRISE.prepare_enterprise
FORM_SPEC = ENTERPRISE.FORM_SPEC
