"""Shared fields and display values for the carbon accounting form."""

from __future__ import annotations

import re
from decimal import Decimal, localcontext

from PySide6.QtWidgets import QLineEdit, QWidget

from packages.core.decimal_policy import DecimalPolicy
from packages.standards.carbon_material import FuelPath, FuelType

from .field_specs import get_field_spec, ui_to_domain_value


_PROCESS_DEFAULT_PARAMETERS = {
    "calcination": ("CAR-PAR-K1", "第5.2.2条"),
    "baking": ("CAR-PAR-K2", "第5.2.3条"),
    "graphitization": ("CAR-PAR-K3", "第5.2.4条"),
}


_REPORT_SOURCE_OPTIONS = (
    ("燃料", "CAR-SRC-FUEL-001"),
    ("煅烧", "CAR-SRC-CALCINATION-001"),
    ("焙烧/炭化", "CAR-SRC-BAKING-001"),
    ("石墨化", "CAR-SRC-GRAPHITIZATION-001"),
    ("烟气焚烧", "CAR-SRC-FUME-INCINERATION-001"),
    ("烟气脱硫", "CAR-SRC-FGD-001"),
    ("购入电力", "CAR-SRC-PURCHASED-ELECTRICITY-001"),
    ("输出电力", "CAR-SRC-EXPORTED-ELECTRICITY-001"),
    ("购入热力", "CAR-SRC-PURCHASED-HEAT-001"),
    ("输出热力", "CAR-SRC-EXPORTED-HEAT-001"),
)


_FUEL_C1_ACTIVITY_PATH = {
    FuelType.NATURAL_GAS: FuelPath.VOLUME,
    FuelType.BLAST_FURNACE_GAS: FuelPath.VOLUME,
    FuelType.CONVERTER_GAS: FuelPath.VOLUME,
    FuelType.COKE_OVEN_GAS: FuelPath.VOLUME,
    FuelType.OTHER_GAS: FuelPath.VOLUME,
    FuelType.REFINERY_DRY_GAS: FuelPath.MASS,
}


_C2_CARBONATES = (
    ("CaCO₃", "car-par-c2-caco3"),
    ("MgCO₃", "car-par-c2-mgco3"),
    ("Na₂CO₃", "car-par-c2-na2co3"),
    ("NaHCO₃", "car-par-c2-nahco3"),
    ("FeCO₃", "car-par-c2-feco3"),
    ("MnCO₃", "car-par-c2-mnco3"),
    ("BaCO₃", "car-par-c2-baco3"),
    ("Li₂CO₃", "car-par-c2-li2co3"),
    ("K₂CO₃", "car-par-c2-k2co3"),
    ("SrCO₃", "car-par-c2-srco3"),
    ("CaMg(CO₃)₂", "car-par-c2-camgco3-2"),
)


_INTERNAL_TOKEN_RE = re.compile(r"\b(?:CAR|GEN)-[A-Z0-9-]+\b")


_INTERNAL_VARIABLE_RE = re.compile(r"\b(?:k[123]|resolver|candidate)\b", re.IGNORECASE)


def _field(parent: QWidget, object_name: str, placeholder: str = "") -> QLineEdit:
    edit = QLineEdit(parent)
    edit.setObjectName(object_name)
    edit.setPlaceholderText(placeholder)
    return edit


def _value(edit: QLineEdit) -> str | None:
    text = edit.text().strip()
    return text or None


def _ui_value(internal_key: str, edit: QLineEdit) -> str | None:
    return ui_to_domain_value(get_field_spec(internal_key), _value(edit))


def _enum(value: object, enum_type):
    if isinstance(value, enum_type):
        return value
    if isinstance(value, str):
        return enum_type(value)
    raise ValueError(f"unexpected enum value: {value!r}")


def _domain_unit(unit: str) -> str:
    """Translate display-safe Unicode subscripts to the Domain unit spelling."""

    return unit.replace("₂", "2").replace("³", "3").replace("⁴", "4")


def _display_unit(unit: str) -> str:
    """Return the business-facing spelling of a calculation unit."""

    return unit.replace("tCO2", "tCO₂")


def _display_amount(value: Decimal, unit: str) -> str:
    """Format a Domain amount for ordinary UI display without mutating it."""

    amount = Decimal(str(value))
    if amount.is_zero():
        amount = amount.copy_abs()
    return f"{_display_compact_decimal(amount)} {_display_unit(unit)}"


def _display_compact_decimal(value: Decimal) -> str:
    """Format only the UI copy, without reducing the authoritative Decimal."""

    amount = Decimal(str(value))
    if amount.is_zero():
        return "0.00"
    places = max(2, -amount.adjusted() + 2)
    policy = DecimalPolicy()
    if places > 12:
        with localcontext(policy.context()):
            return f"{amount:.3E}"
    rounded = policy.round_for_display(amount, places)
    if rounded.is_zero():
        with localcontext(policy.context()):
            return f"{amount:.3E}"
    return f"{rounded:.2f}" if places == 2 else format(rounded, "f").rstrip("0").rstrip(".")
