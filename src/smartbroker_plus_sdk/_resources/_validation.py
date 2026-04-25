"""Shared validation helpers for resource path segments."""

import re
from typing import Optional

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


def _check_int(raw: object, label: str) -> None:
    if raw is None:
        return
    if not isinstance(raw, int):
        raise ValueError(f"{label} must be an int, got {type(raw).__name__}")
    if isinstance(raw, bool):
        raise ValueError(f"{label} must be an int, got {type(raw).__name__}")


def validate_pagination(
    page_offset: Optional[int],
    page_size: Optional[int],
) -> None:
    """Validate pagination parameters.

    Args:
        page_offset: Zero-based page offset, or None to skip.
        page_size: Number of items per page, or None to skip.

    Raises:
        ValueError: If page_offset or page_size is not a plain int, page_offset < 0,
            or page_size <= 0.
    """
    _check_int(page_offset, "page_offset")
    _check_int(page_size, "page_size")
    if page_offset is not None and page_offset < 0:
        raise ValueError(f"page_offset must be >= 0, got {page_offset}")
    if page_size is not None and page_size <= 0:
        raise ValueError(f"page_size must be > 0, got {page_size}")
