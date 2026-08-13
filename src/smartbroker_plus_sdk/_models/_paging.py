"""Shared pagination value object."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Paging:
    """Row-cursor pagination parameters shared across list resources.

    ``page_offset`` is a 1-based cursor over *rows*, not a page number: it is
    the position of the first item to return. Successive pages therefore
    advance by ``page_size`` — ``1``, ``1 + page_size``, ``1 + 2 * page_size``,
    and so on. Advancing it by one re-reads all but one row of the previous
    page. Use :meth:`for_page` rather than doing that arithmetic by hand.

    Args:
        page_offset: 1-based index of the first item to return.
        page_size: Number of items per page, must be positive.

    Raises:
        ValueError: If page_offset < 1 or page_size < 1.
    """

    page_offset: int = 1
    page_size: int = 20

    @classmethod
    def for_page(cls, page_ordinal: int, page_size: int = 20) -> "Paging":
        """Build the paging for the ``page_ordinal``-th page of ``page_size`` items.

        Args:
            page_ordinal: 1-based page number — the first page is ``1``.
            page_size: Number of items per page, must be positive.

        Returns:
            Paging whose ``page_offset`` is the first row of that page.

        Raises:
            ValueError: If page_ordinal < 1.
        """
        if page_ordinal < 1:
            raise ValueError(f"page_ordinal must be >= 1, got {page_ordinal}")
        return cls(
            page_offset=1 + (page_ordinal - 1) * page_size,
            page_size=page_size,
        )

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
