"""Tests for the complete-pagination walk over the V2 account transactions.

The walk is exercised through ``SmartbrokerClient`` and its async twin so that
a break anywhere between the client wiring and the query string fails here.
Stubs answer at the HTTP boundary and index their fixture list by the offset
they are handed: a stub that returned a canned page for any offset could not
tell a row cursor from a page index, which is how the defect behind the
row-cursor fix stayed invisible.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

from collections.abc import AsyncIterator, Iterator
from typing import Optional, cast

import httpx
import pytest
from mockito import mock, when

from smartbroker_plus_sdk import (
    AccountTransactionV2,
    AccountTransactionV2ListFilters,
    AccountTransactionsV2,
    AsyncSmartbrokerClient,
    Paging,
    SmartbrokerClient,
)

_PORTFOLIO = "P-1"
_ACCOUNT = "ACC-42"
_BASE_URL = "https://api.example.com"
_TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
_CREDENTIAL_LIFETIME_S = 300
_REQUEST_CAP = 50

_PAGE_SIZE = 3
_TRANSACTION_IDS = ["T1", "T2", "T3", "T4", "T5", "T6", "T7"]
_ROW_CURSOR_OFFSETS = [1, 4, 7]


def _transaction_json(transaction_id: str) -> dict[str, object]:
    return {
        "internalTransactionId": transaction_id,
        "bookingDate": "2026-04-28",
        "transactionType": "SEPACREDITENTRY",
        "transactionState": "CONFIRMED",
        "amount": 12.5,
    }


def _make_response(json_body: object) -> httpx.Response:
    return httpx.Response(
        200,
        json=json_body,
        request=httpx.Request("GET", "http://test/"),
    )


class _RowCursorTransactionPages:
    """Serve a fixture list the way the vendor does — ``pageOffset`` is a row.

    Args:
        transaction_ids: The whole result set, in server order.
        report_total: Whether the answer carries ``totalRows``. Switched off,
            it models a server that leaves the count unset, so an empty page
            is the only exhaustion signal left.
    """

    def __init__(
        self,
        transaction_ids: list[str],
        *,
        report_total: bool = True,
    ) -> None:
        self._transaction_ids = transaction_ids
        self._report_total = report_total
        self.offsets: list[int] = []

    def __call__(self, *args: object, **kwargs: object) -> httpx.Response:
        params = cast(dict[str, str], kwargs["params"])
        offset = int(params["pageOffset"])
        page_size = int(params["pageSize"])
        self.offsets.append(offset)
        if len(self.offsets) > _REQUEST_CAP:
            raise AssertionError(f"iter_all_v2 did not terminate: {self.offsets}")
        window = self._transaction_ids[offset - 1 : offset - 1 + page_size]
        body: dict[str, object] = {
            "accountTransactionList": [
                _transaction_json(transaction_id) for transaction_id in window
            ],
        }
        if self._report_total:
            body["totalRows"] = len(self._transaction_ids)
        return _make_response(body)


class _PageLengthTotalTransactionPages:
    """Serve a row-cursor result set whose every ``totalRows`` is the page length.

    The shape the vendor's order listing serves in production, applied to the
    count this listing carries: a walk reading it as a result-set size believes
    the first page exhausted the listing.
    """

    def __init__(self, transaction_ids: list[str]) -> None:
        self._transaction_ids = transaction_ids
        self.offsets: list[int] = []

    def __call__(self, *args: object, **kwargs: object) -> httpx.Response:
        params = cast(dict[str, str], kwargs["params"])
        offset = int(params["pageOffset"])
        page_size = int(params["pageSize"])
        self.offsets.append(offset)
        if len(self.offsets) > _REQUEST_CAP:
            raise AssertionError(f"iteration did not terminate: {self.offsets}")
        window = self._transaction_ids[offset - 1 : offset - 1 + page_size]
        return _make_response(
            {
                "accountTransactionList": [
                    _transaction_json(transaction_id) for transaction_id in window
                ],
                "totalRows": len(window),
            },
        )


def _sync_client_answering(pages: object) -> SmartbrokerClient:
    raw = cast(httpx.Client, mock(httpx.Client))
    when(raw).request(...).thenAnswer(pages)
    client = SmartbrokerClient(
        base_url=_BASE_URL,
        token_url=_TOKEN_URL,
        api_key=None,
        httpx_client=raw,
    )
    client.set_credentials("tok", "refresh", _CREDENTIAL_LIFETIME_S)
    return client


def _async_client_answering(
    pages: object,
) -> AsyncSmartbrokerClient:
    raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
    when(raw).request(...).thenAnswer(pages)
    client = AsyncSmartbrokerClient(
        base_url=_BASE_URL,
        token_url=_TOKEN_URL,
        api_key=None,
        httpx_client=raw,
    )
    client.set_credentials("tok", "refresh", _CREDENTIAL_LIFETIME_S)
    return client


def _walk_sync(
    pages: object,
    *,
    page_size: int = _PAGE_SIZE,
    filters: Optional[AccountTransactionV2ListFilters] = None,
) -> Iterator[AccountTransactionV2]:
    client = _sync_client_answering(pages)
    return client.account_transactions.iter_all_v2(
        _PORTFOLIO,
        _ACCOUNT,
        filters=filters,
        page_size=page_size,
    )


def _walk_async(
    pages: object,
    *,
    page_size: int = _PAGE_SIZE,
    filters: Optional[AccountTransactionV2ListFilters] = None,
) -> AsyncIterator[AccountTransactionV2]:
    client = _async_client_answering(pages)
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
        pages = _RowCursorTransactionPages(_TRANSACTION_IDS)

        list(_walk_sync(pages))

        assert pages.offsets == _ROW_CURSOR_OFFSETS

    def test_yields_every_transaction_exactly_once(self) -> None:
        pages = _RowCursorTransactionPages(_TRANSACTION_IDS)

        walked = _walk_sync(pages)

        assert [row.internal_transaction_id for row in walked] == _TRANSACTION_IDS

    @pytest.mark.asyncio
    async def test_async_emits_offsets_advancing_by_the_page_size(self) -> None:
        pages = _RowCursorTransactionPages(_TRANSACTION_IDS)

        await _drain_ids(_walk_async(pages))

        assert pages.offsets == _ROW_CURSOR_OFFSETS

    @pytest.mark.asyncio
    async def test_async_yields_every_transaction_exactly_once(self) -> None:
        pages = _RowCursorTransactionPages(_TRANSACTION_IDS)

        collected = await _drain_ids(_walk_async(pages))

        assert collected == _TRANSACTION_IDS


_FULL_LAST_PAGE_IDS = ["T1", "T2", "T3", "T4", "T5", "T6"]


class TestIterAllV2Exhaustion:
    """The trailing empty page ends the walk, whether or not a count is served.

    The fixture list is an exact multiple of the page size, the case where the
    walk asks once past the end of the set and is answered with nothing.
    """

    def test_a_full_last_page_costs_one_more_request_yielding_nothing(self) -> None:
        pages = _RowCursorTransactionPages(_FULL_LAST_PAGE_IDS)

        collected = list(_walk_sync(pages))

        assert [row.internal_transaction_id for row in collected] == (
            _FULL_LAST_PAGE_IDS
        )
        assert pages.offsets == [1, 4, 7]

    def test_an_empty_page_ends_a_walk_the_server_leaves_uncounted(self) -> None:
        pages = _RowCursorTransactionPages(_FULL_LAST_PAGE_IDS, report_total=False)

        collected = list(_walk_sync(pages))

        assert [row.internal_transaction_id for row in collected] == (
            _FULL_LAST_PAGE_IDS
        )
        assert pages.offsets == [1, 4, 7]

    @pytest.mark.asyncio
    async def test_async_full_last_page_costs_one_more_request_yielding_nothing(
        self,
    ) -> None:
        pages = _RowCursorTransactionPages(_FULL_LAST_PAGE_IDS)

        collected = await _drain_ids(_walk_async(pages))

        assert collected == _FULL_LAST_PAGE_IDS
        assert pages.offsets == [1, 4, 7]

    @pytest.mark.asyncio
    async def test_async_empty_page_ends_a_walk_the_server_leaves_uncounted(
        self,
    ) -> None:
        pages = _RowCursorTransactionPages(_FULL_LAST_PAGE_IDS, report_total=False)

        collected = await _drain_ids(_walk_async(pages))

        assert collected == _FULL_LAST_PAGE_IDS
        assert pages.offsets == [1, 4, 7]


class TestIterAllV2RefusesAnUnwalkableRequest:
    """Nothing reaches the wire when the caller's paging cannot be walked."""

    def test_preset_paging_raises(self) -> None:
        pages = _RowCursorTransactionPages(_TRANSACTION_IDS)
        filters = AccountTransactionV2ListFilters(paging=Paging(page_offset=5))

        with pytest.raises(ValueError, match="iter_all manages pagination"):
            list(_walk_sync(pages, filters=filters))

        assert pages.offsets == []

    def test_a_page_size_beyond_the_declared_ceiling_raises_unsent(self) -> None:
        pages = _RowCursorTransactionPages(_TRANSACTION_IDS)

        with pytest.raises(ValueError, match="page_size"):
            list(_walk_sync(pages, page_size=1000))

        assert pages.offsets == []

    @pytest.mark.asyncio
    async def test_async_preset_paging_raises(self) -> None:
        pages = _RowCursorTransactionPages(_TRANSACTION_IDS)
        filters = AccountTransactionV2ListFilters(paging=Paging(page_offset=5))

        with pytest.raises(ValueError, match="iter_all manages pagination"):
            await _drain_ids(_walk_async(pages, filters=filters))

        assert pages.offsets == []

    @pytest.mark.asyncio
    async def test_async_page_size_beyond_the_declared_ceiling_raises_unsent(
        self,
    ) -> None:
        pages = _RowCursorTransactionPages(_TRANSACTION_IDS)

        with pytest.raises(ValueError, match="page_size"):
            await _drain_ids(_walk_async(pages, page_size=1000))

        assert pages.offsets == []


def _pages_sync(
    pages: object,
    *,
    page_size: int = _PAGE_SIZE,
    filters: Optional[AccountTransactionV2ListFilters] = None,
) -> Iterator[AccountTransactionsV2]:
    client = _sync_client_answering(pages)
    return client.account_transactions.iter_pages_v2(
        _PORTFOLIO,
        _ACCOUNT,
        filters=filters,
        page_size=page_size,
    )


def _pages_async(
    pages: object,
    *,
    page_size: int = _PAGE_SIZE,
    filters: Optional[AccountTransactionV2ListFilters] = None,
) -> AsyncIterator[AccountTransactionsV2]:
    client = _async_client_answering(pages)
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
        pages = _RowCursorTransactionPages(_TRANSACTION_IDS)

        walked = await _drain_response_pages(_pages_sync(pages))

        assert pages.offsets == _ROW_CURSOR_OFFSETS
        assert _ids_of(walked) == [["T1", "T2", "T3"], ["T4", "T5", "T6"], ["T7"]]

    @pytest.mark.asyncio
    async def test_each_page_carries_its_own_reported_total(self) -> None:
        walked = await _drain_response_pages(
            _pages_sync(_RowCursorTransactionPages(_TRANSACTION_IDS)),
        )

        assert [page.total_rows for page in walked] == [7, 7, 7]

    @pytest.mark.asyncio
    async def test_async_yields_each_page_in_server_order(self) -> None:
        pages = _RowCursorTransactionPages(_TRANSACTION_IDS)

        walked = await _drain_response_pages(_pages_async(pages))

        assert pages.offsets == _ROW_CURSOR_OFFSETS
        assert _ids_of(walked) == [["T1", "T2", "T3"], ["T4", "T5", "T6"], ["T7"]]


class TestIterPagesV2Exhaustion:
    """A short or empty page ends the page walk, and no empty page is yielded."""

    @pytest.mark.asyncio
    async def test_a_full_last_page_costs_one_more_request_yielding_nothing(
        self,
    ) -> None:
        pages = _RowCursorTransactionPages(_FULL_LAST_PAGE_IDS)

        walked = await _drain_response_pages(_pages_sync(pages))

        assert pages.offsets == [1, 4, 7]
        assert _ids_of(walked) == [["T1", "T2", "T3"], ["T4", "T5", "T6"]]

    @pytest.mark.asyncio
    async def test_walks_past_a_total_reporting_the_page_length(self) -> None:
        pages = _PageLengthTotalTransactionPages(_TRANSACTION_IDS)

        walked = await _drain_response_pages(_pages_sync(pages))

        assert pages.offsets == _ROW_CURSOR_OFFSETS
        assert _ids_of(walked) == [["T1", "T2", "T3"], ["T4", "T5", "T6"], ["T7"]]

    @pytest.mark.asyncio
    async def test_async_walks_past_a_total_reporting_the_page_length(self) -> None:
        pages = _PageLengthTotalTransactionPages(_TRANSACTION_IDS)

        walked = await _drain_response_pages(_pages_async(pages))

        assert pages.offsets == _ROW_CURSOR_OFFSETS
        assert _ids_of(walked) == [["T1", "T2", "T3"], ["T4", "T5", "T6"], ["T7"]]

    @pytest.mark.asyncio
    async def test_an_empty_page_ends_an_uncounted_walk_and_is_not_yielded(
        self,
    ) -> None:
        pages = _RowCursorTransactionPages(_FULL_LAST_PAGE_IDS, report_total=False)

        walked = await _drain_response_pages(_pages_sync(pages))

        assert pages.offsets == [1, 4, 7]
        assert _ids_of(walked) == [["T1", "T2", "T3"], ["T4", "T5", "T6"]]

    @pytest.mark.asyncio
    async def test_async_an_empty_page_ends_an_uncounted_walk(self) -> None:
        pages = _RowCursorTransactionPages(_FULL_LAST_PAGE_IDS, report_total=False)

        walked = await _drain_response_pages(_pages_async(pages))

        assert pages.offsets == [1, 4, 7]
        assert _ids_of(walked) == [["T1", "T2", "T3"], ["T4", "T5", "T6"]]


class TestIterPagesV2RefusesAnUnwalkableRequest:
    """Nothing reaches the wire when the caller's paging cannot be walked."""

    @pytest.mark.asyncio
    async def test_preset_paging_raises_with_the_unified_message(self) -> None:
        pages = _RowCursorTransactionPages(_TRANSACTION_IDS)
        filters = AccountTransactionV2ListFilters(paging=Paging(page_offset=5))

        with pytest.raises(ValueError, match="iter_all manages pagination"):
            await _drain_response_pages(_pages_sync(pages, filters=filters))

        assert pages.offsets == []

    @pytest.mark.asyncio
    async def test_async_preset_paging_raises_with_the_unified_message(self) -> None:
        pages = _RowCursorTransactionPages(_TRANSACTION_IDS)
        filters = AccountTransactionV2ListFilters(paging=Paging(page_offset=5))

        with pytest.raises(ValueError, match="iter_all manages pagination"):
            await _drain_response_pages(_pages_async(pages, filters=filters))

        assert pages.offsets == []


class TestIterAllV2IsAFlattenedIterPagesV2:
    """Flattening the page walk yields exactly what the item walk yields."""

    @pytest.mark.asyncio
    async def test_the_two_surfaces_agree(self) -> None:
        pages = await _drain_response_pages(
            _pages_sync(_RowCursorTransactionPages(_TRANSACTION_IDS)),
        )
        flattened = [row for page in _ids_of(pages) for row in page]

        walked = list(_walk_sync(_RowCursorTransactionPages(_TRANSACTION_IDS)))

        assert flattened == [row.internal_transaction_id for row in walked]

    @pytest.mark.asyncio
    async def test_async_the_two_surfaces_agree(self) -> None:
        pages = await _drain_response_pages(
            _pages_async(_RowCursorTransactionPages(_TRANSACTION_IDS)),
        )
        flattened = [row for page in _ids_of(pages) for row in page]

        walked = await _drain_ids(
            _walk_async(_RowCursorTransactionPages(_TRANSACTION_IDS)),
        )

        assert flattened == walked
