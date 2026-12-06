from packages.core import Factor, Parameter, ParameterType


class MemoryParameterRepository:
    def __init__(self, parameters: tuple[Parameter, ...], factors: tuple[Factor, ...]) -> None:
        self.parameters = parameters
        self.factors = factors

    def get_parameter(self, parameter_id: str) -> Parameter | None:
        return next((item for item in self.parameters if item.parameter_id == parameter_id), None)

    def get_factor(self, factor_id: str) -> Factor | None:
        return next((item for item in self.factors if item.factor_id == factor_id), None)

    def list_factors(self, parameter_id: str) -> tuple[Factor, ...]:
        return tuple(item for item in self.factors if item.parameter_id == parameter_id)


def make_electricity_parameters() -> tuple[Parameter, Parameter]:
    return (
        Parameter(
            "electricity_emission_factor_national",
            "purchased_electricity",
            ParameterType.ELECTRICITY_EMISSION_FACTOR,
            "全国电力因子",
            "tCO₂/MWh",
            "2025",
        ),
        Parameter(
            "electricity_emission_factor_nonfossil",
            "purchased_electricity",
            ParameterType.ELECTRICITY_EMISSION_FACTOR,
            "非化石能源电力排放因子",
            "tCO₂/MWh",
            "2024",
        ),
    )
