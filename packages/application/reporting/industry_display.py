"""Format frozen industry results without modifying the value used for accounting."""
from decimal import Context, Decimal, localcontext

from packages.standards.industry_formula import POLICY


def display_amount(raw: Decimal | str) -> str:
    value = Decimal(raw)
    with localcontext(Context(prec=POLICY.precision, rounding=POLICY.rounding)):
        if value and (value.adjusted() > 12 or value.adjusted() < -2):
            return format(value, ".6E")
        return POLICY.format_for_display(value)
