"""Declared numeric scope for the carbon-material calculator and its formula helpers."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal, localcontext
from functools import wraps
from typing import Iterator

from packages.core.decimal_policy import DecimalPolicy
from packages.core.errors import DomainValidationError

_ACTIVE_POLICY: ContextVar[DecimalPolicy | None] = ContextVar(
    "qzc_n01c_active_decimal_policy",
    default=None,
)


@contextmanager
def declared_numeric_profile(policy: DecimalPolicy) -> Iterator[DecimalPolicy]:
    """Run one operation sequence under exactly ``policy``.

    Both direct ``Decimal`` expressions and policy-mediated helpers therefore
    observe the same precision and rounding mode.  The ContextVar makes nested
    helper calls explicit without introducing process-global mutable state.
    """

    token = _ACTIVE_POLICY.set(policy)
    try:
        with localcontext(policy.context()):
            yield policy
    finally:
        _ACTIVE_POLICY.reset(token)


def _effective_helper_policy() -> DecimalPolicy:
    """Resolve the policy used by arithmetic helpers.

    Inside an authoritative calculator scope this *must* be the calculator's
    declared policy.  Outside that scope, standalone helper compatibility keeps
    the module's historical default p40/HALF_UP profile.
    """

    policy = _ACTIVE_POLICY.get()
    return policy if policy is not None else DecimalPolicy()


def _declared_d(value: str | Decimal | int) -> Decimal:
    """Parse a finite decimal without introducing a second arithmetic profile."""

    return _effective_helper_policy().parse(value)


def _declared_mul(*values: str | Decimal | int) -> Decimal:
    """Multiply using the active calculator profile, never a hidden p40 scope."""

    policy = _effective_helper_policy()
    result = Decimal("1")
    for value in values:
        result = policy.multiply(result, value)
    return result


def _assert_unit_policy_matches_calculator(calculator) -> None:
    """Reject a mixed Calculator/UnitService numeric profile.

    The normal constructor creates ``UnitService(self.policy)``.  R1 also
    covers dependency injection: an explicitly supplied UnitService may not
    silently carry a different precision/rounding/display profile.
    """

    unit_policy = calculator.units.policy
    if unit_policy != calculator.policy:
        raise DomainValidationError(
            "numeric profile mismatch: UnitService policy must match "
            "CarbonMaterialCalculator policy"
        )


def with_declared_numeric_profile(calculate):
    """Apply the calculator's declared policy at its formal entry point."""

    @wraps(calculate)
    def wrapped(self, input_value, *, calculated_at=None):
        _assert_unit_policy_matches_calculator(self)
        with declared_numeric_profile(self.policy):
            return calculate(self, input_value, calculated_at=calculated_at)

    return wrapped
