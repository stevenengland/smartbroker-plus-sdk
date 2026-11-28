"""Tests for the positions listing, asserted on the wire."""

from collections.abc import AsyncIterator, Callable, Iterator
from typing import NamedTuple, Optional, TypeVar

import httpx
import pytest

from smartbroker_plus_sdk import (
    Paging,
    Position,
    PositionListFilters,
    Positions,
    SortDirection,
)
from tests._fake_broker import (
    Envelope,
    FakeBroker,
    Route,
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
)
from tests.resources._stub_credentials import (
    default_headers,
)

_PORTFOLIO = "P-1"
_ACCOUNT = "ACC-99"
_DEFAULT_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/positions"
_ACCOUNT_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/account/{_ACCOUNT}/positions"
_PORTFOLIO_ROUTE = "/b2b/api/v1/portfolios/{portfolio}/positions"
_ACCOUNT_ROUTE = "/b2b/api/v1/portfolios/{portfolio}/account/{account}/positions"

_INVALID_PORTFOLIO_CASES = (
    ("", "portfolio_id.*invalid characters"),
    ("P/1", "portfolio_id.*invalid characters"),
    ("P 1", "portfolio_id.*invalid characters"),
    ("../admin", "portfolio_id.*invalid characters"),
    ("P-1/../../secret", "portfolio_id.*invalid characters"),
)
_INVALID_PORTFOLIO_IDS = ("empty", "slash", "space", "traversal", "deep-traversal")

_INVALID_ACCOUNT_CASES = (
    ("", "account_number.*invalid characters"),
    ("ACC/99", "account_number.*invalid characters"),
    ("ACC 99", "account_number.*invalid characters"),
    ("../evil", "account_number.*invalid characters"),
)
_INVALID_ACCOUNT_IDS = ("empty", "slash", "space", "traversal")

_T = TypeVar("_T")


def _position_json() -> dict[str, object]:
    return {
        "isin": "US67066G1040",
        "assetName": "Nvidia Corp.",
        "assetShortCode": "NVDA",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "custodyCountry": "US",
        "currency": "USD",
        "units": 10.0,
        "marketValue": 1357.5,
        "profitLossRel": 0.1266,
    }


def _positions_json() -> dict[str, object]:
    return {
        "items": [_position_json()],
        "size": 1,
        "total": 42,
    }


def _listing() -> FakeBroker:
    broker = FakeBroker()
    broker.on("GET", _PORTFOLIO_ROUTE, json=_positions_json())
    broker.on("GET", _ACCOUNT_ROUTE, json=_positions_json())
    return broker


class _SyncAdapter:
    """Thin wrapper turning sync calls into awaitable results."""

    def __init__(self) -> None:
        broker = _listing()
        self.client = wire_client(broker)
        self.sent = broker.requests

    async def get_positions(
        self,
        portfolio_id: str,
        filters: Optional[PositionListFilters] = None,
    ) -> Positions:
        return self.client.positions.get_positions(portfolio_id, filters=filters)

    async def get_positions_for_account(
        self,
        portfolio_id: str,
        account_number: str,
        filters: Optional[PositionListFilters] = None,
    ) -> Positions:
        return self.client.positions.get_positions_for_account(
            portfolio_id,
            account_number=account_number,
            filters=filters,
        )


class _AsyncAdapter:
    """Thin wrapper preserving the async call path."""

    def __init__(self) -> None:
        broker = _listing()
        self.client = async_wire_client(broker)
        self.sent = broker.requests

    async def get_positions(
        self,
        portfolio_id: str,
        filters: Optional[PositionListFilters] = None,
    ) -> Positions:
        return await self.client.positions.get_positions(portfolio_id, filters=filters)

    async def get_positions_for_account(
        self,
        portfolio_id: str,
        account_number: str,
        filters: Optional[PositionListFilters] = None,
    ) -> Positions:
        return await self.client.positions.get_positions_for_account(
            portfolio_id,
            account_number=account_number,
            filters=filters,
        )


_Adapter = type[_SyncAdapter] | type[_AsyncAdapter]


def _only(sent: list[httpx.Request]) -> httpx.Request:
    assert len(sent) == 1
    return sent[0]


def _assert_unfiltered_get(sent: list[httpx.Request], path: str) -> None:
    request = _only(sent)
    assert request.method == "GET"
    assert request.url.path == path
    assert query_of(request) == {}
    assert request.headers["Authorization"] == default_headers()["Authorization"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_adapter",
    [_SyncAdapter, _AsyncAdapter],
    ids=["sync", "async"],
)
class TestPositionsResource:
    """Both clients send and parse the positions listing identically."""

    async def test_get_positions_sends_an_unfiltered_get(
        self,
        make_adapter: _Adapter,
    ) -> None:
        adapter = make_adapter()

        await adapter.get_positions(_PORTFOLIO)

        _assert_unfiltered_get(adapter.sent, _DEFAULT_PATH)

    async def test_get_positions_returns_typed_model(
        self,
        make_adapter: _Adapter,
    ) -> None:
        adapter = make_adapter()
        result = await adapter.get_positions(_PORTFOLIO)

        assert isinstance(result, Positions)
        assert len(result.items) == 1
        assert result.items[0].isin == "US67066G1040"
        assert result.size == 1
        assert result.total == 42

    async def test_get_positions_sends_paging_and_sorting(
        self,
        make_adapter: _Adapter,
    ) -> None:
        adapter = make_adapter()
        filters = PositionListFilters(
            paging=Paging(page_offset=2, page_size=20),
            sort_direction=SortDirection.DESC,
            sort_columns=["units"],
        )

        await adapter.get_positions(_PORTFOLIO, filters=filters)

        assert query_of(_only(adapter.sent)) == {
            "pageOffset": ["2"],
            "pageSize": ["20"],
            "sortDirection": ["DESC"],
            "sortColumns": ["units"],
        }

    async def test_get_positions_sends_paging_alone(
        self,
        make_adapter: _Adapter,
    ) -> None:
        adapter = make_adapter()
        filters = PositionListFilters(paging=Paging(page_offset=5, page_size=10))

        await adapter.get_positions(_PORTFOLIO, filters=filters)

        assert query_of(_only(adapter.sent)) == {
            "pageOffset": ["5"],
            "pageSize": ["10"],
        }

    async def test_default_filters_send_the_first_row(
        self,
        make_adapter: _Adapter,
    ) -> None:
        adapter = make_adapter()

        await adapter.get_positions(_PORTFOLIO, filters=PositionListFilters())

        assert query_of(_only(adapter.sent))["pageOffset"] == ["1"]

    async def test_get_positions_for_account_sends_an_unfiltered_get(
        self,
        make_adapter: _Adapter,
    ) -> None:
        adapter = make_adapter()

        await adapter.get_positions_for_account(_PORTFOLIO, _ACCOUNT)

        _assert_unfiltered_get(adapter.sent, _ACCOUNT_PATH)

    async def test_get_positions_for_account_returns_typed_model(
        self,
        make_adapter: _Adapter,
    ) -> None:
        adapter = make_adapter()
        result = await adapter.get_positions_for_account(_PORTFOLIO, _ACCOUNT)

        assert isinstance(result, Positions)
        assert result.items[0].asset_name == "Nvidia Corp."

    async def test_get_positions_for_account_sends_paging_and_sorting(
        self,
        make_adapter: _Adapter,
    ) -> None:
        adapter = make_adapter()
        filters = PositionListFilters(
            paging=Paging(page_offset=1, page_size=10),
            sort_direction=SortDirection.ASC,
        )

        await adapter.get_positions_for_account(_PORTFOLIO, _ACCOUNT, filters=filters)

        assert query_of(_only(adapter.sent)) == {
            "pageOffset": ["1"],
            "pageSize": ["10"],
            "sortDirection": ["ASC"],
        }

    async def test_a_sort_only_filter_sends_the_default_paging(
        self,
        make_adapter: _Adapter,
    ) -> None:
        adapter = make_adapter()
        filters = PositionListFilters(sort_direction=SortDirection.DESC)

        await adapter.get_positions_for_account(_PORTFOLIO, _ACCOUNT, filters=filters)

        assert query_of(_only(adapter.sent)) == {
            "pageOffset": ["1"],
            "pageSize": ["20"],
            "sortDirection": ["DESC"],
        }

    @pytest.mark.parametrize(
        ("portfolio_id", "match_pattern"),
        _INVALID_PORTFOLIO_CASES,
        ids=_INVALID_PORTFOLIO_IDS,
    )
    async def test_rejects_an_invalid_portfolio_id_before_sending(
        self,
        make_adapter: _Adapter,
        portfolio_id: str,
        match_pattern: str,
    ) -> None:
        adapter = make_adapter()

        with pytest.raises(ValueError, match=match_pattern):
            await adapter.get_positions(portfolio_id)

        assert adapter.sent == []

    @pytest.mark.parametrize(
        ("account_number", "match_pattern"),
        _INVALID_ACCOUNT_CASES,
        ids=_INVALID_ACCOUNT_IDS,
    )
    async def test_rejects_an_invalid_account_number_before_sending(
        self,
        make_adapter: _Adapter,
        account_number: str,
        match_pattern: str,
    ) -> None:
        adapter = make_adapter()

        with pytest.raises(ValueError, match=match_pattern):
            await adapter.get_positions_for_account(_PORTFOLIO, account_number)

        assert adapter.sent == []


class TestPositionListFilters:
    """``PositionListFilters`` composes ``Paging`` and enforces 1-based offsets."""

    def test_default_paging_is_offset_one(self) -> None:
        filters = PositionListFilters()
        assert filters.paging.page_offset == 1
        assert filters.paging.page_size == 20

    def test_offset_zero_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="page_offset"):
            PositionListFilters(paging=Paging(page_offset=0))

    def test_negative_offset_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="page_offset"):
            PositionListFilters(paging=Paging(page_offset=-1))

    def test_zero_size_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="page_size"):
            PositionListFilters(paging=Paging(page_size=0))


def _pos_json(isin: str) -> JsonObject:
    return {
        "isin": isin,
        "assetName": f"Asset {isin}",
        "assetShortCode": isin[:4],
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "custodyCountry": "DE",
        "currency": "EUR",
        "units": 1.0,
        "marketValue": 100.0,
    }


_row_cursor_isins = ["ISIN1", "ISIN2", "ISIN3", "ISIN4", "ISIN5", "ISIN6", "ISIN7"]
_row_cursor_page_size = 3
_row_cursor_offsets = [1, 4, 7]
_row_cursor_pages_isins = [
    ["ISIN1", "ISIN2", "ISIN3"],
    ["ISIN4", "ISIN5", "ISIN6"],
    ["ISIN7"],
]


def _counted_page(window: list[JsonObject], total: int) -> JsonObject:
    return {"items": window, "total": total, "size": len(window)}


def _page_length_page(window: list[JsonObject], total: int) -> JsonObject:
    """The orders listing's production shape: ``total`` is the page length.

    A walk reading the count as a collection size believes the first page
    exhausted the listing.
    """
    return {"items": window, "total": len(window), "size": len(window)}


def _overstated_page(claimed_total: int) -> Envelope:
    """Report a total that outruns the set the server actually has.

    ``Positions.total`` is required, so the count is never absent here the way
    it can be on the account-transaction listing. Overstating it is the same
    situation from the walk's side: the total alone never ends the walk, and
    only the empty page does.
    """
    return lambda window, _total: {
        "items": window,
        "total": claimed_total,
        "size": len(window),
    }


class _Pages(NamedTuple):
    """The fake network and its row-cursor routes, portfolio- and account-scoped."""

    broker: FakeBroker
    portfolio: Route
    account: Route

    @property
    def offsets(self) -> list[int]:
        return self.portfolio.offsets + self.account.offsets

    @property
    def paths(self) -> list[str]:
        return [request.url.path for request in self.broker.requests]


def _pager(isins: list[str], page_body: Envelope = _counted_page) -> _Pages:
    broker = FakeBroker()
    rows = [_pos_json(isin) for isin in isins]
    return _Pages(
        broker,
        broker.paged("GET", _PORTFOLIO_ROUTE, rows, envelope=page_body),
        broker.paged("GET", _ACCOUNT_ROUTE, rows, envelope=page_body),
    )


async def _drain_any(iterator: Iterator[_T] | AsyncIterator[_T]) -> list[_T]:
    if isinstance(iterator, AsyncIterator):
        return [item async for item in iterator]
    return list(iterator)


_Walk = Callable[..., Iterator[Position] | AsyncIterator[Position]]
_PageWalk = Callable[..., Iterator[Positions] | AsyncIterator[Positions]]


def _iter_all(flavor: str, pages: _Pages) -> _Walk:
    if flavor == "sync":
        return wire_client(pages.broker).positions.iter_all
    return async_wire_client(pages.broker).positions.iter_all


def _iter_pages(flavor: str, pages: _Pages) -> _PageWalk:
    if flavor == "sync":
        return wire_client(pages.broker).positions.iter_pages
    return async_wire_client(pages.broker).positions.iter_pages


def _isins_of(walked: list[Positions]) -> list[list[str]]:
    return [[position.isin for position in page.items] for page in walked]


@pytest.mark.asyncio
@pytest.mark.parametrize("flavor", ["sync", "async"])
class TestPositionsIterAllWalksARowCursor:
    """iter_all advances pageOffset by the page size, yielding each position once.

    The walk runs through ``SmartbrokerClient.positions``, so a break in the
    client's own wiring fails these tests too. The fixture list is deliberately
    not a multiple of the page size, so a walk that miscounts the final partial
    page shows up as a missing position rather than as a coincidentally correct
    total.
    """

    async def test_emits_offsets_advancing_by_the_page_size(self, flavor: str) -> None:
        pages = _pager(_row_cursor_isins)

        await _drain_any(
            _iter_all(flavor, pages)(_PORTFOLIO, page_size=_row_cursor_page_size)
        )

        assert pages.offsets == _row_cursor_offsets

    async def test_yields_every_position_exactly_once(self, flavor: str) -> None:
        walked = await _drain_any(
            _iter_all(flavor, _pager(_row_cursor_isins))(
                _PORTFOLIO, page_size=_row_cursor_page_size
            )
        )

        assert [position.isin for position in walked] == _row_cursor_isins

    async def test_account_scoped_iteration_reads_the_account_path(
        self,
        flavor: str,
    ) -> None:
        pages = _pager(["ISIN1", "ISIN2"])

        await _drain_any(
            _iter_all(flavor, pages)(_PORTFOLIO, account_number=_ACCOUNT, page_size=1)
        )

        assert pages.paths == [_ACCOUNT_PATH, _ACCOUNT_PATH, _ACCOUNT_PATH]


@pytest.mark.asyncio
@pytest.mark.parametrize("flavor", ["sync", "async"])
class TestPositionsIterPages:
    """iter_pages yields each response page, keeping the per-page metadata."""

    async def test_advances_the_row_offset_and_stops_on_the_short_page(
        self,
        flavor: str,
    ) -> None:
        pages = _pager(_row_cursor_isins)

        walked = await _drain_any(
            _iter_pages(flavor, pages)(_PORTFOLIO, page_size=_row_cursor_page_size)
        )

        assert pages.offsets == _row_cursor_offsets
        assert _isins_of(walked) == _row_cursor_pages_isins

    async def test_walks_past_a_total_reporting_the_page_length(
        self,
        flavor: str,
    ) -> None:
        pages = _pager(_row_cursor_isins, _page_length_page)

        walked = await _drain_any(
            _iter_pages(flavor, pages)(_PORTFOLIO, page_size=_row_cursor_page_size)
        )

        assert pages.offsets == _row_cursor_offsets
        assert _isins_of(walked) == _row_cursor_pages_isins

    async def test_each_page_carries_its_own_size_and_total(
        self,
        flavor: str,
    ) -> None:
        walked = await _drain_any(
            _iter_pages(flavor, _pager(_row_cursor_isins))(
                _PORTFOLIO, page_size=_row_cursor_page_size
            )
        )

        assert [(page.size, page.total) for page in walked] == [(3, 7), (3, 7), (1, 7)]

    async def test_flattening_the_pages_matches_the_item_level_walk(
        self,
        flavor: str,
    ) -> None:
        pages = await _drain_any(
            _iter_pages(flavor, _pager(_row_cursor_isins))(
                _PORTFOLIO, page_size=_row_cursor_page_size
            )
        )
        flattened = [isin for page in _isins_of(pages) for isin in page]

        walked = await _drain_any(
            _iter_all(flavor, _pager(_row_cursor_isins))(
                _PORTFOLIO, page_size=_row_cursor_page_size
            )
        )

        assert flattened == [position.isin for position in walked]

    async def test_rejects_caller_preset_paging_before_sending(
        self,
        flavor: str,
    ) -> None:
        pages = _pager(_row_cursor_isins)

        with pytest.raises(ValueError, match="iter_all manages pagination"):
            await _drain_any(
                _iter_pages(flavor, pages)(
                    _PORTFOLIO,
                    filters=PositionListFilters(paging=Paging(page_offset=5)),
                )
            )

        assert pages.offsets == []

    async def test_an_empty_page_ends_a_walk_the_total_never_ends(
        self,
        flavor: str,
    ) -> None:
        pages = _pager(["ISIN1", "ISIN2"], _overstated_page(claimed_total=99))

        walked = await _drain_any(_iter_pages(flavor, pages)(_PORTFOLIO, page_size=2))

        assert pages.offsets == [1, 3]
        assert _isins_of(walked) == [["ISIN1", "ISIN2"]]

    async def test_a_listing_ending_on_a_page_boundary_yields_no_empty_page(
        self,
        flavor: str,
    ) -> None:
        pages = _pager(["ISIN1", "ISIN2", "ISIN3", "ISIN4"])

        walked = await _drain_any(_iter_pages(flavor, pages)(_PORTFOLIO, page_size=2))

        assert _isins_of(walked) == [["ISIN1", "ISIN2"], ["ISIN3", "ISIN4"]]

    async def test_account_scoped_iteration_reads_the_account_path(
        self,
        flavor: str,
    ) -> None:
        pages = _pager(["ISIN1"])

        await _drain_any(
            _iter_pages(flavor, pages)(
                _PORTFOLIO,
                account_number=_ACCOUNT,
                page_size=1,
            )
        )

        assert set(pages.paths) == {_ACCOUNT_PATH}
