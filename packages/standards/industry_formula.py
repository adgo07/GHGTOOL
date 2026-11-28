"""Versioned industry subcalculations. Inputs are expressed in each declared unit."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import KW_ONLY, dataclass
from decimal import ROUND_HALF_UP, Decimal, DecimalException, localcontext

from packages.core.decimal_policy import DecimalPolicy, DecimalPolicyError

NUMERIC_CONTRACT_VERSION = "v1"
NUMERIC_PROFILE_ID = "GHGTOOL_CARBON_DECIMAL40_CURRENT"
POLICY = DecimalPolicy(precision=40, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class Field:
    key: str
    label: str
    unit: str
    _: KW_ONLY
    minimum: str | None = "0"
    maximum: str | None = None
    exclusive_minimum: bool = False
    exclusive_maximum: bool = False

    def parse(self, raw: str | int | Decimal) -> Decimal:
        try:
            value = POLICY.parse(raw)
        except DecimalPolicyError as exc:
            raise ValueError(f"请填写有效的{self.label}（{self.unit}）。") from exc
        if self.minimum is not None:
            lower = Decimal(self.minimum)
            if value < lower or (self.exclusive_minimum and value == lower):
                relation = "大于" if self.exclusive_minimum else "不小于"
                raise ValueError(f"{self.label}应{relation} {lower} {self.unit}。")
        if self.maximum is not None:
            upper = Decimal(self.maximum)
            if value > upper or (self.exclusive_maximum and value == upper):
                relation = "小于" if self.exclusive_maximum else "不大于"
                raise ValueError(f"{self.label}应{relation} {upper} {self.unit}。")
        return value


@dataclass(frozen=True, slots=True)
class Formula:
    key: str
    title: str
    clause: str
    fields: tuple[Field, ...]
    unit: str
    evaluate: Callable[[dict[str, Decimal]], Decimal]

    def calculate(self, values: Mapping[str, str | int | Decimal]) -> Decimal:
        if values.keys() - {field.key for field in self.fields}:
            raise ValueError("输入包含其他计算方法的字段，请核对所选方法。")
        with localcontext(POLICY.context()):
            parsed = {}
            for field in self.fields:
                if field.key not in values:
                    raise ValueError(f"请填写{field.label}（{field.unit}）。")
                parsed[field.key] = field.parse(values[field.key])
            try:
                result = +POLICY.parse(self.evaluate(parsed))
            except DecimalException as exc:
                raise ValueError("输入超出可计算范围，请核对数值和单位。") from exc
            if not result.is_finite():
                raise ValueError("分项结果超出可计算范围。")
            return result
