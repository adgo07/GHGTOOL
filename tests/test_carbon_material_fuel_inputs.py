from decimal import Decimal
import unittest

from packages.application.carbon_material_input_sources import (
    build_fuel_input,
    confirmed_fuel_option,
    resolve_fuel_parameter,
)
from packages.application.uat03_parameter_queries import UAT03FuelOption
from packages.core.errors import DomainValidationError
from packages.core.models import Factor, ParameterType, ReviewStatus, ValueType
from packages.standards.carbon_material import FuelPath, FuelType, ParameterSourceKind
from packages.standards.carbon_material_input_policy import InputOrigin


class CarbonMaterialFuelInputsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.values = {
            "fuel_id": "fuel-1",
            "fuel_name": "天然气",
            "row_key": "key",
            "reference": "检测报告第3页",
            "suffix": "oxidation",
            "unit": "ratio",
            "value": "0.990",
            "source_kind": "STANDARD_DEFAULT",
            "factor": Factor(
                factor_id="factor-1",
                parameter_id="oxidation",
                subject_id="fuel-natural-gas",
                parameter_type=ParameterType.OXIDATION_RATE,
                value=Decimal("0.99"),
                unit="ratio",
                version="2025",
                value_type=ValueType.GOVERNMENT_PUBLISHED,
                review_status=ReviewStatus.VERIFIED,
                source_id="source-1",
                source_location="表1",
            ),
            "default_reason": "采用适用缺省值。",
        }

    def test_default_selection_preserves_exact_value_and_factor_provenance(self) -> None:
        value = resolve_fuel_parameter(**self.values)
        self.assertEqual(value.value, Decimal("0.99"))
        self.assertEqual(value.factor_id, "factor-1")
        self.assertEqual(value.source_kind, ParameterSourceKind.OFFICIAL_PUBLISHED)
        self.assertEqual(value.selection_reason, "采用适用缺省值。")
        with self.assertRaisesRegex(DomainValidationError, "保存的碳氧化率与当前缺省值不一致"):
            resolve_fuel_parameter(**{**self.values, "value": "0.9900000001"})

    def test_measured_parameter_preserves_evidence_link(self) -> None:
        value = resolve_fuel_parameter(**{**self.values, "source_kind": "MEASURED", "factor": None})
        self.assertEqual(value.source_kind, ParameterSourceKind.MEASURED)
        self.assertEqual(value.evidence_ref_ids, ("evidence.factor.fuel-1.oxidation",))
        self.assertIn("检测报告第3页", value.source_location)

    def test_alias_matching_does_not_reclassify_a_saved_custom_fuel(self) -> None:
        options = (UAT03FuelOption("fuel-natural-gas", "天然气", ("NG",), FuelType.NATURAL_GAS),)
        self.assertEqual(confirmed_fuel_option(options, "ｎｇ", legacy_custom_identity=False), options[0])
        option = confirmed_fuel_option(options, "ｎｇ", legacy_custom_identity=True)
        value = build_fuel_input(
            row_key="key",
            fuel_id="",
            visible_name="ｎｇ",
            legacy_name="",
            selected_option=option,
            path=FuelPath.VOLUME,
            activity="0",
            carbon_content=None,
            oxidation_rate=None,
            lower_heating_value=None,
        )
        self.assertEqual(value.origin, InputOrigin.CUSTOM)
        self.assertEqual(value.fuel_id, "fuel-key")
        self.assertEqual(value.activity.value, Decimal("0"))
        self.assertIsNone(value.catalog_subject_id)
