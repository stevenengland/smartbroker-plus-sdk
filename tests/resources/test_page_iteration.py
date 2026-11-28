"""Tests for the page walk every paged listing shares, asserted on the wire.

The paged listings — orders (on the V1 path, and on the V2 path that adds
partial executions), positions and V2 account transactions — take unrelated
filter types but walk the vendor's row cursor the same way, so every case runs
against every walk, on both client flavours. A walk
that quietly special-cased one of them, or an async twin that drifted from its
sync source, would pass a single-listing test and fail here.
"""

from collections.abc import AsyncIterable, Callable, Iterable
from typing import Any, NamedTuple, Optional

import httpx
import pytest

from smartbroker_plus_sdk import (
    AccountTransactionV2ListFilters,
    OrderDirectionFilter,
    OrderListFilters,
    OrderStateScope,
    Paging,
    PositionListFilters,
)
from tests._fake_broker import (
    Envelope,
    FakeBroker,
)
from tests._public_client import (
    async_wire_client,
    wire_client,
)
from tests._recorded_requests import (
    query_of,
)
from tests._wire_shapes import (
    JsonObject,
    order_json,
)

_PORTFOLIO = "P-1"
_ACCOUNT = "ACC-42"
_ISIN = "DE0001234567"  # pragma: allowlist secret
_DEFAULT_PAGE_SIZE = 100

_UNIFIED_GUARD_MESSAGE = (
    "iter_all manages pagination; filters must not preset paging "
    "(page_offset/page_size are managed automatically)"
)

_SYNC = "sync"
_ASYNC = "async"
_FLAVOURS = (_SYNC, _ASYNC)

# Keyword arguments for the walk: empty to take the method's default page size.
_Sizing = dict[str, int]
# Open a walk on a client: the method name, the caller's paging, the sizing.
_Walk = Callable[[Any, str, Paging, _Sizing], object]

_ORDERS_ROUTE = "/b2b/api/v1/portfolios/{portfolio}/orders/{scope}"
_ORDERS_V2_ROUTE = "/b2b/api/v2/portfolios/{portfolio}/account/{account}/orders/{scope}"
_POSITIONS_ROUTE = "/b2b/api/v1/portfolios/{portfolio}/positions"
_TRANSACTIONS_ROUTE = (
    "/b2b/api/v2/portfolios/{portfolio}/account/{account}/transactions"
)


class _Listing(NamedTuple):
    """One paged listing: how to walk it, and what its server answers."""

    walk: _Walk
    route: str
    flat: str
    paged: str
    row: Callable[[int], JsonObject]
    page_body: Envelope
    filter_query: dict[str, list[str]]


def _walk_orders(client: Any, method: str, paging: Paging, sizing: _Sizing) -> object:
    filters = OrderListFilters(
        order_direction=OrderDirectionFilter.ALL,
        isin=_ISIN,
        paging=paging,
    )
    walk = getattr(client.orders, method)
    return walk(_PORTFOLIO, scope=OrderStateScope.ALL, filters=filters, **sizing)


def _walk_orders_with_partial_executions(
    client: Any, method: str, paging: Paging, sizing: _Sizing
) -> object:
    filters = OrderListFilters(
        order_direction=OrderDirectionFilter.ALL,
        isin=_ISIN,
        paging=paging,
    )
    walk = getattr(client.orders, method)
    return walk(
        _PORTFOLIO,
        scope=OrderStateScope.ALL,
        filters=filters,
        account_number=_ACCOUNT,
        include_partial_executions=True,
        **sizing,
    )


def _walk_positions(
    client: Any, method: str, paging: Paging, sizing: _Sizing
) -> object:
    filters = PositionListFilters(sort_columns=["isin"], paging=paging)
    walk = getattr(client.positions, method)
    return walk(_PORTFOLIO, filters=filters, **sizing)


def _walk_account_transactions(
    client: Any, method: str, paging: Paging, sizing: _Sizing
) -> object:
    filters = AccountTransactionV2ListFilters(
        show_executed_transactions=True,
        paging=paging,
    )
    walk = getattr(client.account_transactions, method)
    return walk(_PORTFOLIO, _ACCOUNT, filters=filters, **sizing)


def _order_row(row: int) -> JsonObject:
    return order_json(id=row, number=f"ORD{row:04d}", isin=_ISIN)


def _position_row(row: int) -> JsonObject:
    return {
        "isin": f"ISIN{row}",
        "assetName": "Asset",
        "assetShortCode": "ASSE",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "custodyCountry": "DE",
        "currency": "EUR",
        "units": 1.0,
        "marketValue": 100.0,
    }


def _transaction_row(row: int) -> JsonObject:
    return {"internalTransactionId": f"T{row}", "amount": 1.0}


def _items_page(window: list[JsonObject], total: int) -> JsonObject:
    return {"items": window, "size": len(window), "total": total}


def _transactions_page(window: list[JsonObject], total: int) -> JsonObject:
    return {"accountTransactionList": window, "totalRows": total}


_LISTINGS = [
    pytest.param(
        _Listing(
            _walk_orders,
            _ORDERS_ROUTE,
            "iter_all",
            "iter_pages",
            _order_row,
            _items_page,
            {"orderDirection": ["ALL"], "isin": [_ISIN]},
        ),
        id="orders",
    ),
    pytest.param(
        _Listing(
            _walk_orders_with_partial_executions,
            _ORDERS_V2_ROUTE,
            "iter_all",
            "iter_pages",
            _order_row,
            _items_page,
            {"orderDirection": ["ALL"], "isin": [_ISIN]},
        ),
        id="orders_v2",
    ),
    pytest.param(
        _Listing(
            _walk_positions,
            _POSITIONS_ROUTE,
            "iter_all",
            "iter_pages",
            _position_row,
            _items_page,
            {"sortColumns": ["isin"]},
        ),
        id="positions",
    ),
    pytest.param(
        _Listing(
            _walk_account_transactions,
            _TRANSACTIONS_ROUTE,
            "iter_all_v2",
            "iter_pages_v2",
            _transaction_row,
            _transactions_page,
            {"showExecutedTransactions": ["true"]},
        ),
        id="account_transactions_v2",
    ),
]
_each_listing = pytest.mark.parametrize("listing", _LISTINGS)
_each_flavour = pytest.mark.parametrize("flavour", _FLAVOURS)


def _rows(listing: _Listing, row_count: int) -> list[JsonObject]:
    return [listing.row(row) for row in range(1, row_count + 1)]


def _pager(listing: _Listing, row_count: int) -> FakeBroker:
    broker = FakeBroker()
    rows = _rows(listing, row_count)
    broker.paged("GET", listing.route, rows, envelope=listing.page_body)
    return broker


def _pages_in_turn(listing: _Listing, *row_counts: int) -> FakeBroker:
    """Answer successive page requests with pages of these sizes, whatever they ask."""
    broker = FakeBroker()
    for row_count in row_counts:
        body = listing.page_body(_rows(listing, row_count), row_count)
        broker.on("GET", listing.route, json=body, times=1)
    return broker


def _client(flavour: str, broker: FakeBroker) -> tuple[Any, list[httpx.Request]]:
    if flavour == _SYNC:
        return wire_client(broker), broker.requests
    return async_wire_client(broker), broker.requests


async def _drain(walk: object) -> list[object]:
    if isinstance(walk, AsyncIterable):
        return [item async for item in walk]
    assert isinstance(walk, Iterable)
    return list(walk)


async def _walk(
    flavour: str,
    listing: _Listing,
    broker: FakeBroker,
    *,
    page_size: Optional[int],
    paging: Optional[Paging] = None,
    paged: bool = False,
) -> tuple[list[object], list[httpx.Request]]:
    client, sent = _client(flavour, broker)
    sizing: _Sizing = {} if page_size is None else {"page_size": page_size}
    method = listing.paged if paged else listing.flat
    walked = await _drain(listing.walk(client, method, paging or Paging(), sizing))
    return walked, sent


def _offsets(sent: list[httpx.Request]) -> list[int]:
    return [int(query_of(request)["pageOffset"][0]) for request in sent]


@pytest.mark.asyncio
@_each_flavour
@_each_listing
class TestTheWalkAdvancesARowCursor:
    """Each page request moves ``pageOffset`` on by the page size, in rows."""

    async def test_steps_through_rows_by_the_page_size(
        self, flavour: str, listing: _Listing
    ) -> None:
        walked, sent = await _walk(
            flavour, listing, _pager(listing, 250), page_size=100
        )

        assert _offsets(sent) == [1, 101, 201]
        assert len(walked) == 250

    async def test_every_page_asks_for_the_same_page_size(
        self, flavour: str, listing: _Listing
    ) -> None:
        _, sent = await _walk(flavour, listing, _pager(listing, 240), page_size=25)

        assert _offsets(sent) == [1 + 25 * page for page in range(10)]
        assert {query_of(request)["pageSize"][0] for request in sent} == {"25"}

    @pytest.mark.parametrize("paged", [False, True], ids=["items", "pages"])
    async def test_carries_every_non_paging_filter_to_every_page(
        self, flavour: str, listing: _Listing, paged: bool
    ) -> None:
        _, sent = await _walk(
            flavour, listing, _pager(listing, 50), page_size=20, paged=paged
        )

        assert len(sent) == 3
        for request in sent:
            query = query_of(request)
            filters = {
                key: values
                for key, values in query.items()
                if key not in {"pageOffset", "pageSize"}
            }
            assert filters == listing.filter_query


@pytest.mark.asyncio
@_each_flavour
@_each_listing
class TestTheDefaultPageSize:
    """Without a ``page_size`` the walk asks for a hundred rows a page."""

    @pytest.mark.parametrize("paged", [False, True], ids=["items", "pages"])
    async def test_asks_for_a_hundred_rows_a_page(
        self, flavour: str, listing: _Listing, paged: bool
    ) -> None:
        walked, sent = await _walk(
            flavour, listing, _pager(listing, 150), page_size=None, paged=paged
        )

        assert _offsets(sent) == [1, 1 + _DEFAULT_PAGE_SIZE]
        assert {query_of(request)["pageSize"][0] for request in sent} == {"100"}
        assert walked


@pytest.mark.asyncio
@_each_flavour
@_each_listing
class TestPresetPagingGuard:
    """A walk refuses paging the caller set for itself, before any request."""

    @pytest.mark.parametrize("paged", [False, True], ids=["items", "pages"])
    @pytest.mark.parametrize(
        "preset",
        [Paging(page_offset=21), Paging(page_size=50), Paging(2, 5)],
        ids=["offset", "size", "both"],
    )
    async def test_rejects_non_default_paging_unsent(
        self, flavour: str, listing: _Listing, preset: Paging, paged: bool
    ) -> None:
        client, sent = _client(flavour, _pager(listing, 5))
        method = listing.paged if paged else listing.flat

        with pytest.raises(ValueError, match="iter_all manages pagination"):
            await _drain(listing.walk(client, method, preset, {"page_size": 20}))

        assert sent == []

    async def test_the_message_names_what_the_walk_manages(
        self, flavour: str, listing: _Listing
    ) -> None:
        with pytest.raises(ValueError) as raised:
            await _walk(
                flavour,
                listing,
                _pager(listing, 5),
                page_size=20,
                paging=Paging(page_offset=21),
            )

        assert str(raised.value) == _UNIFIED_GUARD_MESSAGE

    async def test_accepts_default_paging(
        self, flavour: str, listing: _Listing
    ) -> None:
        walked, sent = await _walk(flavour, listing, _pager(listing, 5), page_size=20)

        assert len(walked) == 5
        assert len(sent) == 1


@pytest.mark.asyncio
@_each_flavour
@_each_listing
class TestFinalPageRule:
    """The walk ends on the page's shape and nothing else."""

    async def test_a_page_holding_what_was_asked_for_is_not_the_last(
        self, flavour: str, listing: _Listing
    ) -> None:
        _, sent = await _walk(
            flavour,
            listing,
            _pages_in_turn(listing, 20, 3),
            page_size=20,
        )

        assert _offsets(sent) == [1, 21]

    async def test_a_page_holding_less_than_was_asked_for_is_the_last(
        self, flavour: str, listing: _Listing
    ) -> None:
        walked, sent = await _walk(flavour, listing, _pager(listing, 19), page_size=20)

        assert _offsets(sent) == [1]
        assert len(walked) == 19

    async def test_an_empty_page_is_the_last(
        self, flavour: str, listing: _Listing
    ) -> None:
        walked, sent = await _walk(flavour, listing, _pager(listing, 0), page_size=20)

        assert _offsets(sent) == [1]
        assert walked == []

    async def test_a_collection_ending_on_a_page_boundary_ends_on_the_empty_page(
        self, flavour: str, listing: _Listing
    ) -> None:
        walked, sent = await _walk(flavour, listing, _pager(listing, 40), page_size=20)

        assert _offsets(sent) == [1, 21, 41]
        assert len(walked) == 40

    async def test_a_page_holding_more_than_was_asked_for_is_not_the_last(
        self, flavour: str, listing: _Listing
    ) -> None:
        walked, sent = await _walk(
            flavour,
            listing,
            _pages_in_turn(listing, 21, 0),
            page_size=20,
        )

        assert _offsets(sent) == [1, 21]
        assert len(walked) == 21
