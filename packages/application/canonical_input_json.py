"""Strict JSON syntax shared by the standard envelope and its typed payload."""

import json
from typing import Any

from .canonical_input_errors import CanonicalInputCodecError


def _reject_constant(value: str) -> None:
    raise CanonicalInputCodecError(f"invalid JSON constant: {value}")


def _object_without_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise CanonicalInputCodecError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def load_canonical_input_json(payload: str) -> Any:
    if not isinstance(payload, str):
        raise CanonicalInputCodecError("canonical input payload must be text")
    try:
        return json.loads(
            payload,
            parse_constant=_reject_constant,
            object_pairs_hook=_object_without_duplicate_keys,
        )
    except (json.JSONDecodeError, RecursionError) as exc:
        raise CanonicalInputCodecError(f"invalid canonical input JSON: {exc}") from exc
