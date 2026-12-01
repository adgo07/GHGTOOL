"""Read-only query context from an open accounting draft."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date

from packages.standards.industry_electricity_scope import MARKET_SCOPE, qualified_zero_inputs

@dataclass(frozen=True, slots=True)
class FactorLibraryContext:
    standard_id: str
    standard_version: str
    accounting_year: int | None
    activity: str | None = None
    conditions: Mapping[str, str] = field(default_factory=dict)
    parameter: str | None = None
    period_start: date | None = None
    period_end: date | None = None
    selected_factor_id: str | None = None


def qualified_market_purchase_condition(
    standard_id: str, tables: Mapping[str, list[dict[str, str]]], *, scope_confirmed: bool,
) -> str | None:
    """Resolve a purchase condition from the evidence entered across the project."""
    if standard_id not in MARKET_SCOPE:
        return None
    try:
        _, has_market_purchase = qualified_zero_inputs(standard_id, tables)
    except ValueError:
        return None
    if has_market_purchase:
        return "是"
    return "否" if scope_confirmed else None
