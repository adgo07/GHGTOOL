"""Display a nonzero frozen value that would look like zero after rounding."""

from decimal import Decimal, localcontext

from packages.core.decimal_policy import DecimalPolicy


def preserve_displayed_nonzero(number: Decimal, displayed: str) -> str:
    if number and Decimal(displayed) == 0:
        with localcontext(DecimalPolicy().context()):
            return format(number, ".2E")
    return displayed
