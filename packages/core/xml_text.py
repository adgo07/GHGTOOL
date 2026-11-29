"""XML 1.0 character compatibility for reportable text."""

import re


_ILLEGAL_XML_CHAR = re.compile(r"[^\x09\x0A\x0D\x20-\uD7FF\uE000-\uFFFD\U00010000-\U0010FFFF]")


def unsupported_xml_character(text: object) -> str | None:
    if isinstance(text, str) and (match := _ILLEGAL_XML_CHAR.search(text)):
        return f"U+{ord(match[0]):04X}"
    return None


def xml_display_text(text: str) -> str:
    """Represent unsupported legacy characters visibly without mutating their source."""
    return _ILLEGAL_XML_CHAR.sub(lambda match: f"〔原字符 U+{ord(match[0]):04X}〕", text)
