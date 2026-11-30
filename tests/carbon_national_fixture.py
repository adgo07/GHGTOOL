"""Isolated synthetic parameter bindings for tests of non-catalog workflows."""

import json
from unittest.mock import patch

from packages.application.carbon_accounting import create_g06_parameter_resolver
from packages.core.parameter_resolution import ParameterResolver
from packages.standards.carbon_material import STANDARD_ID
from packages.standards.national_default_factors import _load_asset


def patch_carbon_factors(*scopes, valid_from="2020-01-01", valid_to="2040-12-31"):
    """Each scope supplies role, subject, value, unit, region, and direction."""
    entries = []
    bindings = []
    for index, (role, subject, value, unit, region, direction) in enumerate(scopes, 1):
        verification_id = f"test.national.{index}"
        entries.append({
            "verification_id": verification_id, "factor_id": f"test.factor.{index}",
            "value": value, "unit": unit, "source_id": "test.source", "source_version": "test.v1",
            "source_url": f"https://example.invalid/factors/{index}",
            "source_location": f"测试设定条目 {index}", "factor_year": 2024,
            "applicability": "独立软件链路测试使用，业务值及适用范围由测试定义",
        })
        bindings.append({
            "verification_id": verification_id, "standard_id": STANDARD_ID, "role": role,
            "subject_id": subject, "region": region, "direction": direction,
            "valid_from": valid_from, "valid_to": valid_to, "value": value, "unit": unit,
            "applicability_evidence": "由测试设定适用范围",
        })
    source = _load_asset(json.dumps({"asset_version": "test.v1", "entries": entries, "bindings": bindings}))
    return patch("packages.standards.national_default_factors._bindings", return_value=source)


def retired_catalog_resolver(repository):
    """Exercise historical catalog structure and binding evidence in isolation."""
    with patch("packages.standards.carbon_material_national_defaults.CarbonMaterialParameterResolver", ParameterResolver):
        return create_g06_parameter_resolver(repository)


GAS_SCOPES = (
    ("fuel.fch", "natural_gas", ".0138", "tC/GJ", None, None),
    ("fuel.oxidation", "natural_gas", ".9860", "ratio", None, None),
)

PROCESS_SCOPES = (
    ("process.k1", "calcination", ".272", "ratio", None, None),
    ("process.k2", "baking", ".268", "ratio", None, None),
    ("process.k3", "graphitization", ".286", "ratio", None, None),
)

PROJECT_SCOPES = (
    PROCESS_SCOPES[0],
    ("electricity.factor.electricity_emission_factor_national", "purchased_electricity", ".4918",
     "tCO2/MWh", None, "purchase"),
    ("fuel.fch", "diesel", ".024", "tC/GJ", None, None),
    ("fuel.oxidation", "diesel", ".981", "ratio", None, None),
    ("fuel.fch", "coke_oven_gas", ".018", "tC/GJ", None, None),
    ("fuel.oxidation", "coke_oven_gas", ".977", "ratio", None, None),
    *GAS_SCOPES,
)

HEAT_SCOPES = (
    ("heat.factor", "purchased_heat", ".14", "tCO2/GJ", None, "purchase"),
    ("heat.factor", "purchased_heat", ".19", "tCO2/GJ", None, "export"),
)

POWER_CASES = (
    ("全国", None, "表1", "electricity_emission_factor_national", "0.4321", "43.21"),
    ("全国", None, "表4", "electricity_emission_factor_national_average_excluding_market_nonfossil", "0.6123", "61.23"),
    ("全国", None, "表5", "electricity_emission_factor_national_fossil", "0.7456", "74.56"),
    ("区域", "西北", "表2", "electricity_emission_factor_regional_average", "0.5234", "52.34"),
    ("省级", "宁夏", "表3", "electricity_emission_factor_provincial_average", "0.5876", "58.76"),
)
POWER_SCOPES = tuple(
    (f"electricity.factor.{parameter_id}", "purchased_electricity", value, "tCO2/MWh", region, direction)
    for direction in ("purchase", "export")
    for _, region, _, parameter_id, value, _ in POWER_CASES
)
