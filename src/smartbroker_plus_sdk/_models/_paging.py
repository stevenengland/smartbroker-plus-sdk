"""Shared pagination value object."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Paging:
    """1-based pagination parameters shared across list resources.

    Args:
        page_offset: Page number, starting at 1.
        page_size: Number of items per page, must be positive.

    Raises:
        ValueError: If page_offset < 1 or page_size < 1.
    """

    page_offset: int = 1
    page_size: int = 20

    def __post_init__(self) -> None:
        if self.page_offset < 1:
            raise ValueError(f"page_offset must be >= 1, got {self.page_offset}")
        if self.page_size < 1:
            raise ValueError(f"page_size must be >= 1, got {self.page_size}")

    def to_query_params(self) -> dict[str, str]:
        """Serialize to wire query-param dict with API key names."""
        return {
            "pageOffset": str(self.page_offset),
            "pageSize": str(self.page_size),
        }
