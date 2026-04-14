"""Shared validation helpers for resource path segments."""

import re

_PATH_SEGMENT_PATTERN = re.compile(r"[\w\-]+\Z")


def validate_path_segment(segment: str, label: str) -> str:
    """Validate that a string is safe for URL path interpolation.

    Args:
        segment: The path segment value to validate.
        label: Human-readable name for error messages.

    Returns:
        The validated segment, unchanged.

    Raises:
        ValueError: If the segment contains disallowed characters.
    """
    if not _PATH_SEGMENT_PATTERN.fullmatch(segment):
        raise ValueError(
            f"{label} contains invalid characters: {segment!r}",
        )
    return segment
