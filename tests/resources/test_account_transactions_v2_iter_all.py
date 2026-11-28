"""Tests for the complete-pagination walk over the V2 account transactions.

The walk is exercised through ``SmartbrokerClient`` and its async twin so that
a break anywhere between the client wiring and the query string fails here.
Stubs answer at the HTTP boundary and index their fixture list by the offset
they are handed: a stub that returned a canned page for any offset could not
tell a row cursor from a page index, which is how the defect behind the
row-cursor fix stayed invisible.
"""

from collections.abc import AsyncIterator, Callable, Iterator
from typing import NamedTuple, Optional

import pytest

from smartbroker_plus_sdk import (
    AccountTransactionsV2,
    AccountTransactionV2,
    AccountTransactionV2ListFilters,
    Paging,
)
from tests._fake_broker import (
    FakeBroker,
    Route,
)
from tests._public_client import (
    async_wire_client,
    wire_client,
)
from tests._wire_shapes import (
    JsonObject,
)
from tests.resources._account_transactions_stubs import (
    V2_ROUTE,
)

_PORTFOLIO = "P-1"
_ACCOUNT = "ACC-42"

_PAGE_SIZE = 3
_TRANSACTION_IDS = ["T1", "T2", "T3", "T4", "T5", "T6", "T7"]
_ROW_CURSOR_OFFSETS = [1, 4, 7]


def _transaction_json(transaction_id: str) -> JsonObject:
    return {
        "internalTransactionId": transaction_id,
        "bookingDate": "2026-04-28",
        "transactionType": "SEPACREDITENTRY",
        "transactionState": "CONFIRMED",
        "amount": 12.5,
    }


def _counted_page(window: list[JsonObject], total: int) -> JsonObject:
    return {"accountTransactionList": window, "totalRows": total}


def _uncounted_page(window: list[JsonObject], total: int) -> JsonObject:
    """A server that leaves the count unset: an empty page is the only end signal."""
    return {"accountTransactionList": window}


def _page_length_page(window: list[JsonObject], total: int) -> JsonObject:
    """The order listing's production shape: ``totalRows`` is the page length.

    A walk reading it as a result-set size believes the first page exhausted
    the listing.
    """
    return {"accountTransactionList": window, "totalRows": len(window)}


class _Pages(NamedTuple):
    """The fake network serving the listing, and the paged route answering it."""

    broker: FakeBroker
    route: Route


def _served(transaction_ids: list[str], envelope: Callable[..., JsonObject]) -> _Pages:
    broker = FakeBroker()
    rows = [_transaction_json(transaction_id) for transaction_id in transaction_ids]
    return _Pages(broker, broker.paged("GET", V2_ROUTE, rows, envelope=envelope))


def _row_cursor_pages(
    transaction_ids: list[str],
    *,
    report_total: bool = True,
) -> _Pages:
    return _served(transaction_ids, _counted_page if report_total else _uncounted_page)


def _page_length_total_pages(transaction_ids: list[str]) -> _Pages:
    return _served(transaction_ids, _page_length_page)


def _walk_sync(
    pages: _Pages,
    *,
    page_size: int = _PAGE_SIZE,
    filters: Optional[AccountTransactionV2ListFilters] = None,
) -> Iterator[AccountTransactionV2]:
    client = wire_client(pages.broker)
    return client.account_transactions.iter_all_v2(
        _PORTFOLIO,
        _ACCOUNT,
        filters=filters,
        page_size=page_size,
    )


def _walk_async(
    pages: _Pages,
    *,
    page_size: int = _PAGE_SIZE,
    filters: Optional[AccountTransactionV2ListFilters] = None,
) -> AsyncIterator[AccountTransactionV2]:
    client = async_wire_client(pages.broker)
    return client.account_transactions.iter_all_v2(
        _PORTFOLIO,
        _ACCOUNT,
        filters=filters,
        page_size=page_size,
    )


async def _drain_ids(
    iterator: Iterator[AccountTransactionV2] | AsyncIterator[AccountTransactionV2],
) -> list[Optional[str]]:
    if isinstance(iterator, AsyncIterator):
        return [row.internal_transaction_id async for row in iterator]
    return [row.internal_transaction_id for row in iterator]


class TestIterAllV2WalksARowCursor:
    """The walk advances ``pageOffset`` by the page size, once per page.

    The fixture list is deliberately not a multiple of the page size, so a
    walk that miscounts its final partial page shows up as a missing
    transaction rather than as a coincidentally correct total.
    """

    def test_emits_offsets_advancing_by_the_page_size(self) -> None:
        pages = _row_cursor_pages(_TRANSACTION_IDS)

        list(_walk_sync(pages))

        assert pages.route.offsets == _ROW_CURSOR_OFFSETS

    def test_yields_every_transaction_exactly_once(self) -> None:
        pages = _row_cursor_pages(_TRANSACTION_IDS)

        walked = _walk_sync(pages)

        assert [row.internal_transaction_id for row in walked] == _TRANSACTION_IDS

    @pytest.mark.asyncio
    async def test_async_emits_offsets_advancing_by_the_page_size(self) -> None:
        pages = _row_cursor_pages(_TRANSACTION_IDS)

        await _drain_ids(_walk_async(pages))

        assert pages.route.offsets == _ROW_CURSOR_OFFSETS

    @pytest.mark.asyncio
    async def test_async_yields_every_transaction_exactly_once(self) -> None:
        pages = _row_cursor_pages(_TRANSACTION_IDS)

        collected = await _drain_ids(_walk_async(pages))

        assert collected == _TRANSACTION_IDS


_FULL_LAST_PAGE_IDS = ["T1", "T2", "T3", "T4", "T5", "T6"]


class TestIterAllV2Exhaustion:
    """The trailing empty page ends the walk, whether or not a count is served.

    The fixture list is an exact multiple of the page size, the case where the
    walk asks once past the end of the set and is answered with nothing.
    """

    def test_a_full_last_page_costs_one_more_request_yielding_nothing(self) -> None:
        pages = _row_cursor_pages(_FULL_LAST_PAGE_IDS)

        collected = list(_walk_sync(pages))

        assert [row.internal_transaction_id for row in collected] == (
            _FULL_LAST_PAGE_IDS
        )
        assert pages.route.offsets == [1, 4, 7]

    def test_an_empty_page_ends_a_walk_the_server_leaves_uncounted(self) -> None:
        pages = _row_cursor_pages(_FULL_LAST_PAGE_IDS, report_total=False)

        collected = list(_walk_sync(pages))

        assert [row.internal_transaction_id for row in collected] == (
            _FULL_LAST_PAGE_IDS
        )
        assert pages.route.offsets == [1, 4, 7]

    @pytest.mark.asyncio
    async def test_async_full_last_page_costs_one_more_request_yielding_nothing(
        self,
    ) -> None:
        pages = _row_cursor_pages(_FULL_LAST_PAGE_IDS)

        collected = await _drain_ids(_walk_async(pages))

        assert collected == _FULL_LAST_PAGE_IDS
        assert pages.route.offsets == [1, 4, 7]

    @pytest.mark.asyncio
    async def test_async_empty_page_ends_a_walk_the_server_leaves_uncounted(
        self,
    ) -> None:
        pages = _row_cursor_pages(_FULL_LAST_PAGE_IDS, report_total=False)

        collected = await _drain_ids(_walk_async(pages))

        assert collected == _FULL_LAST_PAGE_IDS
        assert pages.route.offsets == [1, 4, 7]


class TestIterAllV2RefusesAnUnwalkableRequest:
    """Nothing reaches the wire when the caller's paging cannot be walked."""

    def test_preset_paging_raises(self) -> None:
        pages = _row_cursor_pages(_TRANSACTION_IDS)
        filters = AccountTransactionV2ListFilters(paging=Paging(page_offset=5))

        with pytest.raises(ValueError, match="iter_all manages pagination"):
            list(_walk_sync(pages, filters=filters))

        assert pages.route.offsets == []

    def test_a_page_size_beyond_the_declared_ceiling_raises_unsent(self) -> None:
        pages = _row_cursor_pages(_TRANSACTION_IDS)

        with pytest.raises(ValueError, match="page_size"):
            list(_walk_sync(pages, page_size=1000))

        assert pages.route.offsets == []

    @pytest.mark.asyncio
    async def test_async_preset_paging_raises(self) -> None:
        pages = _row_cursor_pages(_TRANSACTION_IDS)
        filters = AccountTransactionV2ListFilters(paging=Paging(page_offset=5))

        with pytest.raises(ValueError, match="iter_all manages pagination"):
            await _drain_ids(_walk_async(pages, filters=filters))

        assert pages.route.offsets == []

    @pytest.mark.asyncio
    async def test_async_page_size_beyond_the_declared_ceiling_raises_unsent(
        self,
    ) -> None:
        pages = _row_cursor_pages(_TRANSACTION_IDS)

        with pytest.raises(ValueError, match="page_size"):
            await _drain_ids(_walk_async(pages, page_size=1000))

        assert pages.route.offsets == []


def _pages_sync(
    pages: _Pages,
    *,
    page_size: int = _PAGE_SIZE,
    filters: Optional[AccountTransactionV2ListFilters] = None,
) -> Iterator[AccountTransactionsV2]:
    client = wire_client(pages.broker)
    return client.account_transactions.iter_pages_v2(
        _PORTFOLIO,
        _ACCOUNT,
        filters=filters,
        page_size=page_size,
    )


def _pages_async(
    pages: _Pages,
    *,
    page_size: int = _PAGE_SIZE,
    filters: Optional[AccountTransactionV2ListFilters] = None,
) -> AsyncIterator[AccountTransactionsV2]:
    client = async_wire_client(pages.broker)
    return client.account_transactions.iter_pages_v2(
        _PORTFOLIO,
        _ACCOUNT,
        filters=filters,
        page_size=page_size,
    )


async def _drain_response_pages(
    iterator: Iterator[AccountTransactionsV2] | AsyncIterator[AccountTransactionsV2],
) -> list[AccountTransactionsV2]:
    if isinstance(iterator, AsyncIterator):
        return [page async for page in iterator]
    return list(iterator)


_PageIds = list[Optional[str]]


def _ids_of(pages: list[AccountTransactionsV2]) -> list[_PageIds]:
    return [
        [row.internal_transaction_id for row in page.account_transaction_list]
        for page in pages
    ]


class TestIterPagesV2WalksARowCursor:
    """The page-level walk advances ``pageOffset`` by the page size."""

    @pytest.mark.asyncio
    async def test_yields_each_page_in_server_order(self) -> None:
        pages = _row_cursor_pages(_TRANSACTION_IDS)

        walked = await _drain_response_pages(_pages_sync(pages))

        assert pages.route.offsets == _ROW_CURSOR_OFFSETS
        assert _ids_of(walked) == [["T1", "T2", "T3"], ["T4", "T5", "T6"], ["T7"]]

    @pytest.mark.asyncio
    async def test_each_page_carries_its_own_reported_total(self) -> None:
        walked = await _drain_response_pages(
            _pages_sync(_row_cursor_pages(_TRANSACTION_IDS)),
        )

        assert [page.total_rows for page in walked] == [7, 7, 7]

    @pytest.mark.asyncio
    async def test_async_yields_each_page_in_server_order(self) -> None:
        pages = _row_cursor_pages(_TRANSACTION_IDS)

        walked = await _drain_response_pages(_pages_async(pages))

        assert pages.route.offsets == _ROW_CURSOR_OFFSETS
        assert _ids_of(walked) == [["T1", "T2", "T3"], ["T4", "T5", "T6"], ["T7"]]


class TestIterPagesV2Exhaustion:
    """A short or empty page ends the page walk, and no empty page is yielded."""

    @pytest.mark.asyncio
    async def test_a_full_last_page_costs_one_more_request_yielding_nothing(
        self,
    ) -> None:
        pages = _row_cursor_pages(_FULL_LAST_PAGE_IDS)

        walked = await _drain_response_pages(_pages_sync(pages))

        assert pages.route.offsets == [1, 4, 7]
        assert _ids_of(walked) == [["T1", "T2", "T3"], ["T4", "T5", "T6"]]

    @pytest.mark.asyncio
    async def test_walks_past_a_total_reporting_the_page_length(self) -> None:
        pages = _page_length_total_pages(_TRANSACTION_IDS)

        walked = await _drain_response_pages(_pages_sync(pages))

        assert pages.route.offsets == _ROW_CURSOR_OFFSETS
        assert _ids_of(walked) == [["T1", "T2", "T3"], ["T4", "T5", "T6"], ["T7"]]

    @pytest.mark.asyncio
    async def test_async_walks_past_a_total_reporting_the_page_length(self) -> None:
        pages = _page_length_total_pages(_TRANSACTION_IDS)

        walked = await _drain_response_pages(_pages_async(pages))

        assert pages.route.offsets == _ROW_CURSOR_OFFSETS
        assert _ids_of(walked) == [["T1", "T2", "T3"], ["T4", "T5", "T6"], ["T7"]]

    @pytest.mark.asyncio
    async def test_an_empty_page_ends_an_uncounted_walk_and_is_not_yielded(
        self,
    ) -> None:
        pages = _row_cursor_pages(_FULL_LAST_PAGE_IDS, report_total=False)

        walked = await _drain_response_pages(_pages_sync(pages))

        assert pages.route.offsets == [1, 4, 7]
        assert _ids_of(walked) == [["T1", "T2", "T3"], ["T4", "T5", "T6"]]

    @pytest.mark.asyncio
    async def test_async_an_empty_page_ends_an_uncounted_walk(self) -> None:
        pages = _row_cursor_pages(_FULL_LAST_PAGE_IDS, report_total=False)

        walked = await _drain_response_pages(_pages_async(pages))

        assert pages.route.offsets == [1, 4, 7]
        assert _ids_of(walked) == [["T1", "T2", "T3"], ["T4", "T5", "T6"]]


class TestIterPagesV2RefusesAnUnwalkableRequest:
    """Nothing reaches the wire when the caller's paging cannot be walked."""

    @pytest.mark.asyncio
    async def test_preset_paging_raises_with_the_unified_message(self) -> None:
        pages = _row_cursor_pages(_TRANSACTION_IDS)
        filters = AccountTransactionV2ListFilters(paging=Paging(page_offset=5))

        with pytest.raises(ValueError, match="iter_all manages pagination"):
            await _drain_response_pages(_pages_sync(pages, filters=filters))

        assert pages.route.offsets == []

    @pytest.mark.asyncio
    async def test_async_preset_paging_raises_with_the_unified_message(self) -> None:
        pages = _row_cursor_pages(_TRANSACTION_IDS)
        filters = AccountTransactionV2ListFilters(paging=Paging(page_offset=5))

        with pytest.raises(ValueError, match="iter_all manages pagination"):
            await _drain_response_pages(_pages_async(pages, filters=filters))

        assert pages.route.offsets == []


class TestIterAllV2IsAFlattenedIterPagesV2:
    """Flattening the page walk yields exactly what the item walk yields."""

    @pytest.mark.asyncio
    async def test_the_two_surfaces_agree(self) -> None:
        pages = await _drain_response_pages(
            _pages_sync(_row_cursor_pages(_TRANSACTION_IDS)),
        )
        flattened = [row for page in _ids_of(pages) for row in page]

        walked = list(_walk_sync(_row_cursor_pages(_TRANSACTION_IDS)))

        assert flattened == [row.internal_transaction_id for row in walked]

    @pytest.mark.asyncio
    async def test_async_the_two_surfaces_agree(self) -> None:
        pages = await _drain_response_pages(
            _pages_async(_row_cursor_pages(_TRANSACTION_IDS)),
        )
        flattened = [row for page in _ids_of(pages) for row in page]

        walked = await _drain_ids(
            _walk_async(_row_cursor_pages(_TRANSACTION_IDS)),
        )

        assert flattened == walked
