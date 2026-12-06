"""Format frozen industry results without modifying the value used for accounting."""
from decimal import Context, Decimal, InvalidOperation, localcontext
import re

from packages.standards.industry_formula import POLICY


def display_amount(raw: Decimal | str) -> str:
    value = Decimal(raw)
    with localcontext(Context(prec=POLICY.precision, rounding=POLICY.rounding)):
        if value and (value.adjusted() > 12 or value.adjusted() < -2):
            return format(value, ".6E")
        return group_decimal_text(POLICY.format_for_display(value))


def group_decimal_text(value: str) -> str:
    """Group an ordinary numeric display without altering its fractional digits."""
    if not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", value):
        return value
    integer, point, fraction = value.partition(".")
    grouped = re.sub(r"(?<=[0-9])(?=(?:[0-9]{3})+$)", ",", integer)
    return grouped + point + fraction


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
        return display_factor(value)
    with localcontext(POLICY.context()):
        shown = format(value, ".8g")
    digits, marker, exponent = shown.partition("e")
    if "." in digits:
        digits = digits.rstrip("0").rstrip(".")
    return digits + (f"E{exponent}" if marker else "")


def display_factor(value: Decimal) -> str:
    """Keep ordinary factors at four decimals without turning a nonzero factor into zero."""
    with localcontext(POLICY.context()):
        shown = POLICY.format_for_display(value, 4)
        if value and Decimal(shown).is_zero():
            return format(value, ".3E")
        return shown
