"""Tests for walking ``client.orders`` page by page: ``iter_all`` and ``iter_pages``."""

from typing import AsyncIterator, Iterator, TypeVar

import httpx
import pytest

from smartbroker_plus_sdk import (
    AsyncSmartbrokerClient,
    Order,
    OrderDirectionFilter,
    OrderListFilters,
    OrderStateScope,
    OrdersV2,
    Paging,
    SmartbrokerClient,
)
from smartbroker_plus_sdk.trading import Orders as OrdersModel
from tests._fake_broker import (
    REQUEST_CAP,
    FakeBroker,
    Route,
)
from tests._public_client import (
    async_wire_client,
    wire_client,
)
from tests._wire_shapes import (
    JsonObject,
    order_json,
)

_PORTFOLIO = "P-1"


def _order_json(order_id: int) -> JsonObject:
    return order_json(id=order_id, number=f"ORD{order_id:04d}", isin="US67066G1040")


_row_cursor_order_ids = [1, 2, 3, 4, 5, 6, 7]
_row_cursor_page_size = 3
_row_cursor_offsets = [1, 4, 7]

_V1_LIST_PATH = (
    f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/{OrderStateScope.ALL.value}"
)
_V2_LIST_PATH = (
    f"/b2b/api/v2/portfolios/{_PORTFOLIO}/orders/{OrderStateScope.ALL.value}"
)


def _listing_page(rows: list[JsonObject], total: int) -> JsonObject:
    return {"items": rows, "total": total, "size": len(rows)}


def _listing_page_with_summaries(rows: list[JsonObject], total: int) -> JsonObject:
    """Wrap a page with a summaries map the way swagger declares it.

    The vendor types ``partialExecutionSummaries`` as an object whose
    additional properties are order items, keyed by order number — the shape
    :class:`OrdersV2` already models. The fixture keys by the order numbers on
    the page it accompanies, so a merge across pages is observable.
    """
    summaries = {str(row["number"]): row for row in rows}
    return {**_listing_page(rows, total), "partialExecutionSummaries": summaries}


def _page_length_total_page(rows: list[JsonObject], total: int) -> JsonObject:
    """Wrap a page whose ``total`` reports its own length.

    The production shape of the orders listing: ``total`` tracks the number of
    items in the answer rather than the size of the collection, so a walk that
    reads it as a collection count believes the first page exhausted the
    listing.
    """
    return _listing_page(rows, len(rows))


_LIST_PATH_ANY_VERSION = (
    f"/b2b/api/{{version}}/portfolios/{_PORTFOLIO}/orders/{OrderStateScope.ALL.value}"
)


def _paths(route: Route) -> list[str]:
    return [request.url.path for request in route.requests]


def _order_pages(
    order_ids: list[int],
    *,
    with_summaries: bool = False,
) -> tuple[FakeBroker, Route]:
    """Serve a row-cursor listing on both API versions, recording each page.

    The request path is the only place the V1/V2 routing decision becomes
    visible, and it has to be re-made for every page rather than for the first
    one alone, so the route answers either version and the test reads the
    path of every page off it.
    """
    page_body = _listing_page_with_summaries if with_summaries else _listing_page
    broker = FakeBroker()
    route = broker.paged(
        "GET",
        _LIST_PATH_ANY_VERSION,
        [_order_json(order_id) for order_id in order_ids],
        envelope=page_body,
    )
    return broker, route


def _page_length_total_pages(order_ids: list[int]) -> tuple[FakeBroker, Route]:
    broker = FakeBroker()
    route = broker.paged(
        "GET",
        _LIST_PATH_ANY_VERSION,
        [_order_json(order_id) for order_id in order_ids],
        envelope=_page_length_total_page,
    )
    return broker, route


def _totalless_order_pages(pages: list[list[int]]) -> tuple[FakeBroker, Route]:
    """Serve pages that omit ``total``, so only an empty page ends the walk."""
    served: list[list[int]] = []

    def _answer(request: httpx.Request) -> httpx.Response:
        if len(served) >= REQUEST_CAP:
            raise AssertionError(f"iteration did not terminate: {route.offsets}")
        index = len(served)
        window = pages[index] if index < len(pages) else []
        served.append(window)
        return httpx.Response(
            200,
            json={
                "items": [_order_json(order_id) for order_id in window],
                "size": len(window),
            },
        )

    broker = FakeBroker()
    route = broker.on("GET", _LIST_PATH_ANY_VERSION, answer=_answer)
    return broker, route


def _client_of(
    flavor: str,
    broker: FakeBroker,
) -> SmartbrokerClient | AsyncSmartbrokerClient:
    if flavor == "sync":
        return wire_client(broker)
    return async_wire_client(broker)


async def _drain_orders(iterator: AsyncIterator[Order]) -> list[Order]:
    return [order async for order in iterator]


class TestOrdersIterAllWalksARowCursor:
    """iter_all advances pageOffset by the page size, yielding each order once.

    The fixture list is deliberately not a multiple of the page size, so a walk
    that miscounts the final partial page shows up as a missing order rather
    than as a coincidentally correct total.
    """

    def test_emits_offsets_advancing_by_the_page_size(self) -> None:
        broker, pages = _order_pages(_row_cursor_order_ids)
        client = wire_client(broker)

        list(
            client.orders.iter_all(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
                page_size=_row_cursor_page_size,
            )
        )

        assert pages.offsets == _row_cursor_offsets

    def test_yields_every_order_exactly_once(self) -> None:
        client = wire_client(_order_pages(_row_cursor_order_ids)[0])

        collected = list(
            client.orders.iter_all(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
                page_size=_row_cursor_page_size,
            )
        )

        assert [order.id for order in collected] == _row_cursor_order_ids

    def test_a_short_last_page_ends_the_walk_after_the_total(self) -> None:
        broker, pages = _order_pages([1, 2, 3])
        client = wire_client(broker)

        collected = list(
            client.orders.iter_all(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
                page_size=2,
            )
        )

        assert [order.id for order in collected] == [1, 2, 3]
        assert pages.offsets == [1, 3]
        assert len(broker.requests) == 2

    @pytest.mark.asyncio
    async def test_async_emits_offsets_advancing_by_the_page_size(self) -> None:
        broker, pages = _order_pages(_row_cursor_order_ids)
        client = async_wire_client(broker)

        await _drain_orders(
            client.orders.iter_all(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
                page_size=_row_cursor_page_size,
            )
        )

        assert pages.offsets == _row_cursor_offsets

    @pytest.mark.asyncio
    async def test_async_yields_every_order_exactly_once(self) -> None:
        client = async_wire_client(_order_pages(_row_cursor_order_ids)[0])

        collected = await _drain_orders(
            client.orders.iter_all(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
                page_size=_row_cursor_page_size,
            )
        )

        assert [order.id for order in collected] == _row_cursor_order_ids

    @pytest.mark.asyncio
    async def test_async_a_short_last_page_ends_the_walk_after_the_total(
        self,
    ) -> None:
        broker, pages = _order_pages([1, 2, 3])
        client = async_wire_client(broker)

        collected = await _drain_orders(
            client.orders.iter_all(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
                page_size=2,
            )
        )

        assert [order.id for order in collected] == [1, 2, 3]
        assert pages.offsets == [1, 3]
        assert len(broker.requests) == 2


_PageT = TypeVar("_PageT")

_OrderPage = OrdersModel | OrdersV2
_AnyOrderPages = Iterator[_OrderPage] | AsyncIterator[_OrderPage]


def _all_orders_filters() -> OrderListFilters:
    return OrderListFilters(order_direction=OrderDirectionFilter.ALL)


async def _drain_pages(
    iterator: Iterator[_PageT] | AsyncIterator[_PageT],
) -> list[_PageT]:
    if isinstance(iterator, AsyncIterator):
        return [page async for page in iterator]
    return list(iterator)


class TestOrdersIterPagesWithPartialExecutions:
    """The flag drives the V2 path for every page, not merely the first."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("flavor", ["sync", "async"])
    async def test_reads_every_page_from_the_v2_path(self, flavor: str) -> None:
        broker, pages = _order_pages(_row_cursor_order_ids, with_summaries=True)
        orders = _client_of(flavor, broker).orders

        await _drain_pages(
            orders.iter_pages(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=_all_orders_filters(),
                page_size=_row_cursor_page_size,
                include_partial_executions=True,
            ),
        )

        assert _paths(pages) == [_V2_LIST_PATH for _ in _row_cursor_offsets]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("flavor", ["sync", "async"])
    async def test_every_yielded_page_exposes_its_own_summaries(
        self,
        flavor: str,
    ) -> None:
        broker, _ = _order_pages(_row_cursor_order_ids, with_summaries=True)
        orders = _client_of(flavor, broker).orders

        walked = await _drain_pages(
            orders.iter_pages(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=_all_orders_filters(),
                page_size=_row_cursor_page_size,
                include_partial_executions=True,
            ),
        )

        assert [sorted(page.partial_execution_summaries or {}) for page in walked] == [
            ["ORD0001", "ORD0002", "ORD0003"],
            ["ORD0004", "ORD0005", "ORD0006"],
            ["ORD0007"],
        ]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("flavor", ["sync", "async"])
    async def test_the_summaries_merge_across_pages_by_order_number(
        self,
        flavor: str,
    ) -> None:
        broker, _ = _order_pages(_row_cursor_order_ids, with_summaries=True)
        orders = _client_of(flavor, broker).orders

        walked = await _drain_pages(
            orders.iter_pages(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=_all_orders_filters(),
                page_size=_row_cursor_page_size,
                include_partial_executions=True,
            ),
        )

        merged: dict[str, Order] = {}
        for page in walked:
            merged |= page.partial_execution_summaries or {}
        assert sorted(merged) == [f"ORD{n:04d}" for n in _row_cursor_order_ids]


class TestOrdersIterPagesDefaultPath:
    """Without the flag the page iterator walks the V1 listing as it always did."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("flavor", ["sync", "async"])
    async def test_reads_every_page_from_the_v1_path(self, flavor: str) -> None:
        broker, pages = _order_pages(_row_cursor_order_ids)
        orders = _client_of(flavor, broker).orders

        await _drain_pages(
            orders.iter_pages(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=_all_orders_filters(),
                page_size=_row_cursor_page_size,
            ),
        )

        assert _paths(pages) == [_V1_LIST_PATH for _ in _row_cursor_offsets]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("flavor", ["sync", "async"])
    async def test_advances_the_row_offset_and_stops_on_the_reported_total(
        self,
        flavor: str,
    ) -> None:
        broker, pages = _order_pages(_row_cursor_order_ids)
        orders = _client_of(flavor, broker).orders

        walked = await _drain_pages(
            orders.iter_pages(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=_all_orders_filters(),
                page_size=_row_cursor_page_size,
            ),
        )

        assert pages.offsets == _row_cursor_offsets
        assert [[order.id for order in page.items] for page in walked] == [
            [1, 2, 3],
            [4, 5, 6],
            [7],
        ]


class TestOrdersIterAllFlagged:
    """iter_all takes the flag as a plain boolean and keeps yielding order items."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("flavor", ["sync", "async"])
    async def test_sources_its_items_from_the_v2_path_when_set(
        self,
        flavor: str,
    ) -> None:
        broker, pages = _order_pages(_row_cursor_order_ids, with_summaries=True)
        orders = _client_of(flavor, broker).orders

        collected = await _drain_pages(
            orders.iter_all(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=_all_orders_filters(),
                page_size=_row_cursor_page_size,
                include_partial_executions=True,
            ),
        )

        assert _paths(pages) == [_V2_LIST_PATH for _ in _row_cursor_offsets]
        assert [order.id for order in collected] == _row_cursor_order_ids

    @pytest.mark.asyncio
    @pytest.mark.parametrize("flavor", ["sync", "async"])
    async def test_reads_the_v1_path_at_the_default_setting(self, flavor: str) -> None:
        broker, pages = _order_pages(_row_cursor_order_ids)
        orders = _client_of(flavor, broker).orders

        collected = await _drain_pages(
            orders.iter_all(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=_all_orders_filters(),
                page_size=_row_cursor_page_size,
            ),
        )

        assert _paths(pages) == [_V1_LIST_PATH for _ in _row_cursor_offsets]
        assert [order.id for order in collected] == _row_cursor_order_ids


class TestOrdersIterAllIsAFlattenedIterPages:
    """Flattening the page iterator yields exactly what iter_all yields."""

    def _pages_of(self, flavor: str, flagged: bool) -> _AnyOrderPages:
        """Forward a runtime bool, the shape a caller threading a setting uses."""
        orders = _client_of(
            flavor,
            _order_pages(_row_cursor_order_ids, with_summaries=flagged)[0],
        ).orders
        return orders.iter_pages(
            _PORTFOLIO,
            scope=OrderStateScope.ALL,
            filters=_all_orders_filters(),
            page_size=_row_cursor_page_size,
            include_partial_executions=flagged,
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize("flavor", ["sync", "async"])
    @pytest.mark.parametrize("flagged", [False, True], ids=["v1", "v2"])
    async def test_the_two_surfaces_agree(self, flavor: str, flagged: bool) -> None:
        pages = await _drain_pages(self._pages_of(flavor, flagged))
        flattened = [order.id for page in pages for order in page.items]

        orders = _client_of(
            flavor,
            _order_pages(_row_cursor_order_ids, with_summaries=flagged)[0],
        ).orders
        walked = await _drain_pages(
            orders.iter_all(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=_all_orders_filters(),
                page_size=_row_cursor_page_size,
                include_partial_executions=flagged,
            ),
        )

        assert flattened == [order.id for order in walked]


class TestOrdersWalkPastAPageLengthTotal:
    """A total equal to the page's own length does not end the walk."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("flavor", ["sync", "async"])
    async def test_iter_pages_yields_every_page(self, flavor: str) -> None:
        broker, _ = _page_length_total_pages(_row_cursor_order_ids)
        orders = _client_of(flavor, broker).orders

        walked = await _drain_pages(
            orders.iter_pages(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=_all_orders_filters(),
                page_size=_row_cursor_page_size,
            ),
        )

        assert [[order.id for order in page.items] for page in walked] == [
            [1, 2, 3],
            [4, 5, 6],
            [7],
        ]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("flavor", ["sync", "async"])
    async def test_every_page_carries_the_total_the_server_sent(
        self,
        flavor: str,
    ) -> None:
        orders = _client_of(
            flavor, _page_length_total_pages(_row_cursor_order_ids)[0]
        ).orders

        walked = await _drain_pages(
            orders.iter_pages(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=_all_orders_filters(),
                page_size=_row_cursor_page_size,
            ),
        )

        assert [page.total for page in walked] == [3, 3, 1]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("flavor", ["sync", "async"])
    async def test_iter_all_yields_every_order(self, flavor: str) -> None:
        broker, pages = _page_length_total_pages(_row_cursor_order_ids)
        orders = _client_of(flavor, broker).orders

        walked = await _drain_pages(
            orders.iter_all(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=_all_orders_filters(),
                page_size=_row_cursor_page_size,
            ),
        )

        assert [order.id for order in walked] == _row_cursor_order_ids
        assert pages.offsets == _row_cursor_offsets


class TestOrdersPageIterationEdges:
    """Guard rejection, absent totals, and the trailing empty page."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("flavor", ["sync", "async"])
    @pytest.mark.parametrize(
        "preset",
        [Paging(page_offset=5), Paging(page_size=5)],
        ids=["offset", "size"],
    )
    async def test_iter_pages_rejects_caller_preset_paging(
        self,
        flavor: str,
        preset: Paging,
    ) -> None:
        orders = _client_of(flavor, _order_pages(_row_cursor_order_ids)[0]).orders
        filters = OrderListFilters(
            order_direction=OrderDirectionFilter.ALL,
            paging=preset,
        )

        with pytest.raises(ValueError, match="iter_all manages pagination"):
            await _drain_pages(
                orders.iter_pages(
                    _PORTFOLIO,
                    scope=OrderStateScope.ALL,
                    filters=filters,
                ),
            )

    @pytest.mark.asyncio
    @pytest.mark.parametrize("flavor", ["sync", "async"])
    @pytest.mark.parametrize(
        "preset",
        [Paging(page_offset=5), Paging(page_size=5)],
        ids=["offset", "size"],
    )
    async def test_iter_all_rejects_caller_preset_paging(
        self,
        flavor: str,
        preset: Paging,
    ) -> None:
        orders = _client_of(flavor, _order_pages(_row_cursor_order_ids)[0]).orders
        filters = OrderListFilters(
            order_direction=OrderDirectionFilter.ALL,
            paging=preset,
        )

        with pytest.raises(ValueError, match="iter_all manages pagination"):
            await _drain_pages(
                orders.iter_all(
                    _PORTFOLIO,
                    scope=OrderStateScope.ALL,
                    filters=filters,
                ),
            )

    @pytest.mark.asyncio
    @pytest.mark.parametrize("flavor", ["sync", "async"])
    async def test_an_empty_page_ends_the_walk_when_the_total_is_absent(
        self,
        flavor: str,
    ) -> None:
        broker, pages = _totalless_order_pages([[1, 2], [3, 4]])
        orders = _client_of(flavor, broker).orders

        walked = await _drain_pages(
            orders.iter_pages(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=_all_orders_filters(),
                page_size=2,
            ),
        )

        assert pages.offsets == [1, 3, 5]
        assert [[order.id for order in page.items] for page in walked] == [
            [1, 2],
            [3, 4],
        ]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("flavor", ["sync", "async"])
    async def test_a_listing_ending_on_a_page_boundary_yields_no_empty_page(
        self,
        flavor: str,
    ) -> None:
        orders = _client_of(flavor, _order_pages([1, 2, 3, 4])[0]).orders

        walked = await _drain_pages(
            orders.iter_pages(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=_all_orders_filters(),
                page_size=2,
            ),
        )

        assert [[order.id for order in page.items] for page in walked] == [
            [1, 2],
            [3, 4],
        ]
