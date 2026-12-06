"""Format frozen industry results without modifying the value used for accounting."""
from decimal import Context, Decimal, InvalidOperation, localcontext

from packages.standards.industry_formula import POLICY

from .numeric_display import display_factor, group_decimal_text


def display_amount(raw: Decimal | str) -> str:
    value = Decimal(raw)
    with localcontext(Context(prec=POLICY.precision, rounding=POLICY.rounding)):
        if value and (value.adjusted() > 12 or value.adjusted() < -2):
            return format(value, ".6E")
        return group_decimal_text(POLICY.format_for_display(value))


def display_parameter(raw: str, label: str, unit: str) -> str:
    """Apply factor precision to business parameters with a factor unit or label."""
    try:
        value = Decimal(raw)
    except InvalidOperation:
        return raw
    if not value.is_finite():
        return raw
    is_factor = unit.startswith(("tCO", "kgCO", "tC/", "kgC/")) or "因子" in label or "含碳量" in label
    if "GWP" in label.upper() or "全球变暖潜势" in label:
        return format(value, "f").rstrip("0").rstrip(".") if value != value.to_integral_value() else str(int(value))
    if is_factor:
        return display_factor(value, policy=POLICY)
    with localcontext(POLICY.context()):
        shown = format(value, ".8g")
    digits, marker, exponent = shown.partition("e")
    if "." in digits:
        digits = digits.rstrip("0").rstrip(".")
    return digits + (f"E{exponent}" if marker else "")
