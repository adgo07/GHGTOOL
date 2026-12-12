"""Input normalization shared by annual accounting implementations."""
from collections.abc import Mapping
from decimal import Decimal

from .industry_formula import POLICY


def _text(value, title, *, required=False):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError(f"{title}须为文本。")
    value = value.strip()
    if required and not value:
        raise ValueError(f"请填写{title}。")
    return value


def _check_fields(obj, allowed, title):
    if not isinstance(obj, Mapping):
        raise ValueError(f"{title}应为一组具名字段。")
    if set(obj) - set(allowed):
        raise ValueError(f"{title}含有其他方法的字段，请核对输入。")


def _rows(value, title):
    if not isinstance(value, list):
        raise ValueError(f"{title}应明确列出每一笔，未发生时填空列表。")
    return value


def _whole_number(raw, title, lower, upper):
    try:
        value = POLICY.parse(raw)
        if value != value.to_integral_value() or not lower <= value <= upper:
            raise ValueError
        return int(value)
    except (ArithmeticError, ValueError):
        raise ValueError(f"{title}须为 {lower}～{upper} 的整数。") from None


def _decimal_input(raw, title):
    """Parse without applying a sign restriction or exposing internal parser diagnostics."""
    try:
        return POLICY.parse(raw)
    except (ArithmeticError, ValueError):
        raise ValueError(f"请填写有效的{title}。") from None


def _number(raw, title, *, minimum=0, maximum=None, positive=False):
    value = _decimal_input(raw, title)
    if value < minimum or (positive and value == 0) or (maximum is not None and value > maximum):
        raise ValueError(f"{title}超出允许范围。")
    return value


def _snapshot(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Mapping):
        return {key: _snapshot(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_snapshot(item) for item in value]
    return value
