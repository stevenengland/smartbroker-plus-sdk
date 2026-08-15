"""Shared page-iteration helpers for the paged resources.

The paged resources — orders, positions and account transactions — walk the
vendor's row cursor the same way, and each used to carry its own copy of the
two helpers that drive that walk: the guard rejecting caller-preset paging and
the computation of the per-page filters. The copies were identical apart from
the filter type they accepted and the wording of the guard's error, so they
live here once instead.

The module is named for page iteration rather than for paging because
``_models/_paging.py`` already owns the paging parameter object itself; two
modules sharing a basename across packages reads as one file in tracebacks and
search results.

The filter types stay independent frozen dataclasses with no common ancestor.
:class:`PagedFilters` is a structural contract, not a base class: it declares
the paging attribute the helpers read and the ``__dataclass_fields__`` marker
that lets :func:`dataclasses.replace` accept a value typed only by the
protocol. Binding the type variable to it is what lets one helper return the
same concrete filter type it was given.
"""

from dataclasses import Field, replace
from typing import ClassVar, Protocol, TypeVar

from smartbroker_plus_sdk._models._paging import Paging

_FieldMap = dict[str, Field[object]]

_PRESET_PAGING_MESSAGE = (
    "iter_all manages pagination; filters must not preset paging "
    "(page_offset/page_size are managed automatically)"
)


class PagedFilters(Protocol):
    """A frozen filter dataclass carrying row-cursor paging."""

    __dataclass_fields__: ClassVar[_FieldMap]

    @property
    def paging(self) -> Paging:
        """Row-cursor pagination parameters."""
        ...


FiltersT = TypeVar("FiltersT", bound=PagedFilters)


def check_iter_all_paging(filters: PagedFilters) -> None:
    """Reject caller-preset paging — the iterators manage pagination themselves.

    Args:
        filters: The base filters the caller handed to an iterator.

    Raises:
        ValueError: When ``filters.paging`` differs from the default ``Paging()``.
    """
    if filters.paging != Paging():
        raise ValueError(_PRESET_PAGING_MESSAGE)


def is_final_page(item_count: int, *, page_size: int) -> bool:
    """Decide whether the page just read is the last one of the walk.

    Termination is a property of the page's *shape*: a server serving a
    collection larger than one page fills every page it sends, so the first
    page that comes back short — or empty — is the end of the collection.

    The count a page reports about the collection is deliberately not consulted.
    The vendor's orders listing sets it to the length of the page it just
    returned rather than to the size of the collection, so a walk gated on it
    stops after the first page and reports success. The other paged endpoints
    report a true count today, but a rule that trusts none of them cannot be
    broken by the next one that stops doing so.

    The price is one extra request when the collection is an exact multiple of
    the page size: the walk asks once more and receives the empty page that
    ends it.

    Args:
        item_count: Number of items the page carried.
        page_size: Number of items the page was asked for.

    Returns:
        True when the walk ends here, False when a further page may follow.
    """
    return item_count < page_size


def iter_all_page_filters(
    filters: FiltersT,
    *,
    page_ordinal: int,
    page_size: int,
) -> FiltersT:
    """Compute the per-page filters for the ``page_ordinal``-th walked page.

    Drives the ``for``/``async for`` loop in the resource bodies: callers
    invoke this once per page with an incrementing ``page_ordinal``. Ordinals
    count pages from 1; the vendor's ``pageOffset`` counts rows, so the emitted
    sequence advances by ``page_size``. :meth:`Paging.for_page` owns that
    conversion.

    The returned filters are the same concrete type as ``filters``, so a
    filter type validating its own paging — as the V2 account-transactions
    filters do against the ceilings swagger declares — rejects an out-of-range
    page here, before it reaches the wire.

    Args:
        filters: The base filters to derive this page from.
        page_ordinal: 1-based page number — the first page is ``1``.
        page_size: Number of items per page.

    Returns:
        A copy of ``filters`` whose paging addresses the requested page.

    Raises:
        ValueError: When ``page_ordinal`` is below 1, or when the derived
            paging violates a constraint the filter type declares.
    """
    return replace(filters, paging=Paging.for_page(page_ordinal, page_size))
