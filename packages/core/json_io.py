"""Stable JSON serialization for local data and fingerprints."""

import json
from typing import Any


def dumps_sorted(value: Any, *, allow_nan: bool = True) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=allow_nan)
