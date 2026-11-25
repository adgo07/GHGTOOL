"""Stable identifiers for industry calculation results, independent of display language and ordering."""
from hashlib import sha256
import json


def line_key(source_key: str, activity_id: str) -> str:
    """Length-independent identity, including when the activity contains delimiters or Chinese."""
    encoded = json.dumps((source_key, activity_id), ensure_ascii=False, separators=(",", ":"))
    return "line." + sha256(encoded.encode("utf-8")).hexdigest()

