"""Shared validators for immutable core models and rules."""

import re

from .errors import DomainValidationError


_STABLE_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")


def require_identifier(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not _STABLE_IDENTIFIER.fullmatch(value):
        raise DomainValidationError(f"{field_name} must be a stable identifier")
    return value


def require_text(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(f"{field_name} is required")
    return value


def require_stripped_text(value: str, field_name: str) -> str:
    return require_text(value, field_name).strip()
