"""Synthetic grid enterprise input for regression tests."""

from packages.standards.grid_enterprise import prepare_enterprise


def example_payload() -> dict:
    """Synthetic acceptance input, not a reference emission factor or enterprise."""
    return prepare_enterprise(
        dict(enterprise_name="电网核算测试企业", year=2025, province="宁夏", scope_confirmed=True,
             on_grid_mwh="1000", imports_mwh="120", exports_mwh="70", sales_mwh="1010",
             electricity_factor="0.25", factor_source="仅供测试的合成因子"),
        {"retirements": [{"equipment": "测试设备甲", "capacity_kg": "100", "recovered_kg": "97"}],
         "repairs": [{"equipment": "测试设备乙", "capacity_kg": "50", "recovered_kg": "49"}]},
    )
