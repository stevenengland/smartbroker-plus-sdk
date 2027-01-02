"""How a text too long to log is cut, and what says so at its end."""

from typing import Optional

TRUNCATION_SUFFIX_TEMPLATE = "… (truncated, {byte_count} bytes total)"


def truncate_body(text: str, *, limit: Optional[int], original_byte_count: int) -> str:
    """Truncate ``text`` to ``limit`` characters, appending the suffix.

    ``limit=None`` disables truncation. The suffix records the original
    byte count of the full body, not the character count of the truncated
    text.
    """
    if limit is None:
        return text
    if len(text) <= limit:
        return text
    suffix = TRUNCATION_SUFFIX_TEMPLATE.format(byte_count=original_byte_count)
    return text[:limit] + suffix
