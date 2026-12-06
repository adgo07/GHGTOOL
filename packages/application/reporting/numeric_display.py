"""Decimal display helpers shared by the saved report projections."""
from decimal import Decimal, localcontext
import re

from packages.core.decimal_policy import DecimalPolicy


def group_decimal_text(value: str) -> str:
    """Group an ordinary numeric display without altering its fractional digits."""
    if not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", value):
        return value
    integer, point, fraction = value.partition(".")
    grouped = re.sub(r"(?<=[0-9])(?=(?:[0-9]{3})+$)", ",", integer)
    return grouped + point + fraction


def display_factor(value: Decimal, *, policy: DecimalPolicy) -> str:
    """Keep ordinary factors at four decimals without turning a nonzero factor into zero."""
    with localcontext(policy.context()):
        shown = policy.format_for_display(value, 4)
        if value and Decimal(shown).is_zero():
            return format(value, ".3E")
        return shown
