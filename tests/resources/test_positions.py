"""Tests for the Positions resource."""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

from collections.abc import AsyncIterator, Iterator
from typing import Optional, TypeVar, cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import (
    AsyncSmartbrokerClient,
    Paging,
    Position,
    Positions as PositionsModel,
    PositionListFilters,
    SmartbrokerClient,
    SortDirection,
)
from smartbroker_plus_sdk.trading import Positions as PositionsResponseModel
from smartbroker_plus_sdk._resources._positions import Positions
from smartbroker_plus_sdk._resources._positions_async import AsyncPositions
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_sdk._transport._auth_policy import (
    ApiKeyBearerPolicy,
    AsyncApiKeyBearerPolicy,
)
from tests.resources._stub_credentials import (  # private-import-allow: test-suite-internal helper
    API_KEY,
    BEARER,
    default_headers,
)

_PORTFOLIO = "P-1"
_BASE_URL = "https://api.example.com"
_TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
_CREDENTIAL_LIFETIME_S = 300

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


def _make_response(json_body: object) -> httpx.Response:
    return httpx.Response(
        200,
        json=json_body,
        request=httpx.Request("GET", "http://test/"),
    )


class _SyncAdapter:
    """Thin wrapper turning sync calls into awaitable results."""

    def __init__(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_response(_positions_json()))
        self.resource = Positions(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy(API_KEY, BEARER)),
        )
        self.raw_client = raw

    async def get_positions(
        self,
        portfolio_id: str,
        filters: Optional[PositionListFilters] = None,
    ) -> PositionsModel:
        return self.resource.get_positions(portfolio_id, filters=filters)

    async def get_positions_for_account(
        self,
        portfolio_id: str,
        account_number: str,
        filters: Optional[PositionListFilters] = None,
    ) -> PositionsModel:
        return self.resource.get_positions_for_account(
            portfolio_id,
            account_number=account_number,
            filters=filters,
        )


class _AsyncAdapter:
    """Thin wrapper preserving the async call path."""

    def __init__(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            _make_response(_positions_json()),
        )
        self.resource = AsyncPositions(
            AsyncHttpTransport(
                client=raw, auth=AsyncApiKeyBearerPolicy(API_KEY, BEARER)
            ),
        )
        self.raw_client = raw

    async def get_positions(
        self,
        portfolio_id: str,
        filters: Optional[PositionListFilters] = None,
    ) -> PositionsModel:
        return await self.resource.get_positions(portfolio_id, filters=filters)

    async def get_positions_for_account(
        self,
        portfolio_id: str,
        account_number: str,
        filters: Optional[PositionListFilters] = None,
    ) -> PositionsModel:
        return await self.resource.get_positions_for_account(
            portfolio_id,
            account_number=account_number,
            filters=filters,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_adapter",
    [_SyncAdapter, _AsyncAdapter],
    ids=["sync", "async"],
)
class TestPositionsResource:
    """Sync and async Positions resource calls transport correctly."""

    async def test_get_positions_calls_correct_path(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        await adapter.get_positions("P-1")

        verify(adapter.raw_client).request(
            "GET",
            "/b2b/api/v1/portfolios/P-1/positions",
            headers=default_headers(),
            json=None,
            params=None,
        )

    async def test_get_positions_returns_typed_model(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        result = await adapter.get_positions("P-1")

        assert isinstance(result, PositionsModel)
        assert len(result.items) == 1
        assert result.items[0].isin == "US67066G1040"
        assert result.size == 1
        assert result.total == 42

    async def test_get_positions_passes_pagination_params(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        filters = PositionListFilters(
            paging=Paging(page_offset=1, page_size=20),
            sort_direction=SortDirection.DESC,
            sort_columns=["units"],
        )
        await adapter.get_positions("P-1", filters=filters)

        verify(adapter.raw_client).request(
            "GET",
            "/b2b/api/v1/portfolios/P-1/positions",
            headers=default_headers(),
            json=None,
            params={
                "pageOffset": "1",
                "pageSize": "20",
                "sortDirection": "DESC",
                "sortColumns": ["units"],
            },
        )

    async def test_get_positions_for_account_calls_correct_path(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        await adapter.get_positions_for_account("P-1", "ACC-99")

        verify(adapter.raw_client).request(
            "GET",
            "/b2b/api/v1/portfolios/P-1/account/ACC-99/positions",
            headers=default_headers(),
            json=None,
            params=None,
        )

    async def test_get_positions_for_account_returns_typed_model(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        result = await adapter.get_positions_for_account("P-1", "ACC-99")

        assert isinstance(result, PositionsModel)
        assert result.items[0].asset_name == "Nvidia Corp."

    async def test_get_positions_for_account_passes_pagination_params(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        filters = PositionListFilters(
            paging=Paging(page_offset=1, page_size=10),
            sort_direction=SortDirection.ASC,
        )
        await adapter.get_positions_for_account(
            "P-1",
            "ACC-99",
            filters=filters,
        )

        verify(adapter.raw_client).request(
            "GET",
            "/b2b/api/v1/portfolios/P-1/account/ACC-99/positions",
            headers=default_headers(),
            json=None,
            params={
                "pageOffset": "1",
                "pageSize": "10",
                "sortDirection": "ASC",
            },
        )


def _pos_json(isin: str) -> dict[str, object]:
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


_request_cap = 50
_row_cursor_isins = ["ISIN1", "ISIN2", "ISIN3", "ISIN4", "ISIN5", "ISIN6", "ISIN7"]
_row_cursor_page_size = 3
_row_cursor_offsets = [1, 4, 7]


class _RowCursorPositionPages:
    """Serve a fixture list the way the vendor does — ``pageOffset`` is a row.

    A stub that answers any offset with a canned page cannot fail against a
    broken walk, which is why the pre-fix suite stayed green. This one indexes
    the fixture list by the offset it is handed and records the sequence. It
    answers at the HTTP boundary, so the walk under test runs through the whole
    client stack rather than through a resource wired by the test.
    """

    def __init__(self, isins: list[str]) -> None:
        self._isins = isins
        self.offsets: list[int] = []
        self.paths: list[str] = []

    def __call__(self, *args: object, **kwargs: object) -> httpx.Response:
        params = cast(dict[str, str], kwargs["params"])
        offset = int(params["pageOffset"])
        page_size = int(params["pageSize"])
        self.offsets.append(offset)
        self.paths.append(str(args[1]))
        if len(self.offsets) > _request_cap:
            raise AssertionError(f"iter_all did not terminate: {self.offsets}")
        window = self._isins[offset - 1 : offset - 1 + page_size]
        return _make_response(
            {
                "items": [_pos_json(isin) for isin in window],
                "total": len(self._isins),
                "size": len(window),
            },
        )


async def _drain_isins(iterator: AsyncIterator[Position]) -> list[str]:
    return [position.isin async for position in iterator]


class TestPositionsIterAllWalksARowCursor:
    """iter_all advances pageOffset by the page size, yielding each position once.

    The walk runs through ``SmartbrokerClient.positions``, so a break in the
    client's own wiring fails these tests too. The fixture list is deliberately
    not a multiple of the page size, so a walk that miscounts the final partial
    page shows up as a missing position rather than as a coincidentally correct
    total.
    """

    def _client_answering(self, pages: _RowCursorPositionPages) -> SmartbrokerClient:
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
        self,
        pages: _RowCursorPositionPages,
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

    def test_emits_offsets_advancing_by_the_page_size(self) -> None:
        pages = _RowCursorPositionPages(_row_cursor_isins)
        client = self._client_answering(pages)

        list(client.positions.iter_all(_PORTFOLIO, page_size=_row_cursor_page_size))

        assert pages.offsets == _row_cursor_offsets

    def test_yields_every_position_exactly_once(self) -> None:
        client = self._client_answering(_RowCursorPositionPages(_row_cursor_isins))

        walked = client.positions.iter_all(_PORTFOLIO, page_size=_row_cursor_page_size)

        assert [position.isin for position in walked] == _row_cursor_isins

    @pytest.mark.asyncio
    async def test_async_emits_offsets_advancing_by_the_page_size(self) -> None:
        pages = _RowCursorPositionPages(_row_cursor_isins)
        client = self._async_client_answering(pages)

        await _drain_isins(
            client.positions.iter_all(_PORTFOLIO, page_size=_row_cursor_page_size),
        )

        assert pages.offsets == _row_cursor_offsets

    @pytest.mark.asyncio
    async def test_async_yields_every_position_exactly_once(self) -> None:
        client = self._async_client_answering(
            _RowCursorPositionPages(_row_cursor_isins),
        )

        collected = await _drain_isins(
            client.positions.iter_all(_PORTFOLIO, page_size=_row_cursor_page_size),
        )

        assert collected == _row_cursor_isins


@pytest.mark.asyncio
@pytest.mark.parametrize("flavor", ["sync", "async"])
class TestPositionsIterAllFacade:
    """Positions.iter_all walks all pages until exhaustion (sync and async)."""

    def _resource(
        self,
        flavor: str,
        pages: list[PositionsResponseModel],
    ) -> tuple[Positions | AsyncPositions, HttpTransport | AsyncHttpTransport]:
        transport: HttpTransport | AsyncHttpTransport
        resource: Positions | AsyncPositions
        if flavor == "sync":
            transport = cast(HttpTransport, mock(HttpTransport))
            resource = Positions(transport)
        else:
            transport = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
            resource = AsyncPositions(transport)
        stub = when(transport).request(...)
        for page in pages:
            stub = stub.thenReturn(page)
        return resource, transport

    async def _drain(
        self,
        iterator: Iterator[_T] | AsyncIterator[_T],
    ) -> list[_T]:
        if isinstance(iterator, AsyncIterator):
            return [item async for item in iterator]
        return list(iterator)

    async def test_iter_all_walks_all_pages(self, flavor: str) -> None:
        page1 = PositionsResponseModel.model_validate(
            {"items": [_pos_json("ISIN1"), _pos_json("ISIN2")], "total": 3, "size": 2},
        )
        page2 = PositionsResponseModel.model_validate(
            {"items": [_pos_json("ISIN3")], "total": 3, "size": 1},
        )
        resource, transport = self._resource(flavor, [page1, page2])

        collected = await self._drain(resource.iter_all(_PORTFOLIO, page_size=2))

        assert [p.isin for p in collected] == ["ISIN1", "ISIN2", "ISIN3"]
        verify(transport, times=2).request(...)

    async def test_iter_all_rejects_preset_pagination(self, flavor: str) -> None:
        resource, _ = self._resource(flavor, [])

        with pytest.raises(ValueError, match="page_offset"):
            await self._drain(
                resource.iter_all(
                    _PORTFOLIO,
                    filters=PositionListFilters(paging=Paging(page_offset=5)),
                )
            )

    async def test_iter_all_account_scoped_passes_account_number(
        self,
        flavor: str,
    ) -> None:
        page = PositionsResponseModel.model_validate(
            {"items": [_pos_json("ISIN1")], "total": 1, "size": 1},
        )
        exhausted = PositionsResponseModel.model_validate(
            {"items": [], "total": 1, "size": 0},
        )
        resource, transport = self._resource(flavor, [page, exhausted])

        await self._drain(
            resource.iter_all(_PORTFOLIO, account_number="ACC-99", page_size=1)
        )

        verify(transport, atleast=1).request(
            "GET",
            f"/b2b/api/v1/portfolios/{_PORTFOLIO}/account/ACC-99/positions",
            ...,
        )


class _OverstatedTotalPositionPages:
    """Serve pages whose reported total outruns the set the server actually has.

    ``Positions.total`` is required, so the count is never absent here the way
    it can be on the account-transaction listing. Overstating it is the same
    situation from the walk's side: the total alone never ends the walk, and
    only the empty page does.
    """

    def __init__(self, isins: list[str], *, claimed_total: int) -> None:
        self._isins = isins
        self._claimed_total = claimed_total
        self.offsets: list[int] = []

    def __call__(self, *args: object, **kwargs: object) -> httpx.Response:
        params = cast(dict[str, str], kwargs["params"])
        offset = int(params["pageOffset"])
        page_size = int(params["pageSize"])
        self.offsets.append(offset)
        if len(self.offsets) > _request_cap:
            raise AssertionError(f"iteration did not terminate: {self.offsets}")
        window = self._isins[offset - 1 : offset - 1 + page_size]
        return _make_response(
            {
                "items": [_pos_json(isin) for isin in window],
                "total": self._claimed_total,
                "size": len(window),
            },
        )


class _PageLengthTotalPositionPages:
    """Serve pages whose every ``total`` is the length of that page.

    The shape the orders listing serves in production, applied to the required
    ``int`` count the positions listing carries: a walk reading the count as a
    collection size believes the first page exhausted the listing.
    """

    def __init__(self, isins: list[str]) -> None:
        self._isins = isins
        self.offsets: list[int] = []

    def __call__(self, *args: object, **kwargs: object) -> httpx.Response:
        params = cast(dict[str, str], kwargs["params"])
        offset = int(params["pageOffset"])
        page_size = int(params["pageSize"])
        self.offsets.append(offset)
        if len(self.offsets) > _request_cap:
            raise AssertionError(f"iteration did not terminate: {self.offsets}")
        window = self._isins[offset - 1 : offset - 1 + page_size]
        return _make_response(
            {
                "items": [_pos_json(isin) for isin in window],
                "total": len(window),
                "size": len(window),
            },
        )


def _positions_of(flavor: str, pages: object) -> Positions | AsyncPositions:
    raw_sync = cast(httpx.Client, mock(httpx.Client))
    raw_async = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
    if flavor == "sync":
        when(raw_sync).request(...).thenAnswer(pages)
        client = SmartbrokerClient(
            base_url=_BASE_URL,
            token_url=_TOKEN_URL,
            api_key=None,
            httpx_client=raw_sync,
        )
        client.set_credentials("tok", "refresh", _CREDENTIAL_LIFETIME_S)
        return client.positions
    when(raw_async).request(...).thenAnswer(pages)
    async_client = AsyncSmartbrokerClient(
        base_url=_BASE_URL,
        token_url=_TOKEN_URL,
        api_key=None,
        httpx_client=raw_async,
    )
    async_client.set_credentials("tok", "refresh", _CREDENTIAL_LIFETIME_S)
    return async_client.positions


async def _drain_any(iterator: Iterator[_T] | AsyncIterator[_T]) -> list[_T]:
    if isinstance(iterator, AsyncIterator):
        return [item async for item in iterator]
    return list(iterator)


@pytest.mark.asyncio
@pytest.mark.parametrize("flavor", ["sync", "async"])
class TestPositionsIterPages:
    """iter_pages yields each response page, keeping the per-page metadata."""

    async def test_advances_the_row_offset_and_stops_on_the_reported_total(
        self,
        flavor: str,
    ) -> None:
        pages = _RowCursorPositionPages(_row_cursor_isins)

        walked = await _drain_any(
            _positions_of(flavor, pages).iter_pages(
                _PORTFOLIO,
                page_size=_row_cursor_page_size,
            ),
        )

        assert pages.offsets == _row_cursor_offsets
        assert [[position.isin for position in page.items] for page in walked] == [
            ["ISIN1", "ISIN2", "ISIN3"],
            ["ISIN4", "ISIN5", "ISIN6"],
            ["ISIN7"],
        ]

    async def test_walks_past_a_total_reporting_the_page_length(
        self,
        flavor: str,
    ) -> None:
        pages = _PageLengthTotalPositionPages(_row_cursor_isins)

        walked = await _drain_any(
            _positions_of(flavor, pages).iter_pages(
                _PORTFOLIO,
                page_size=_row_cursor_page_size,
            ),
        )

        assert pages.offsets == _row_cursor_offsets
        assert [[position.isin for position in page.items] for page in walked] == [
            ["ISIN1", "ISIN2", "ISIN3"],
            ["ISIN4", "ISIN5", "ISIN6"],
            ["ISIN7"],
        ]

    async def test_each_page_carries_its_own_size_and_total(
        self,
        flavor: str,
    ) -> None:
        walked = await _drain_any(
            _positions_of(
                flavor, _RowCursorPositionPages(_row_cursor_isins)
            ).iter_pages(
                _PORTFOLIO,
                page_size=_row_cursor_page_size,
            ),
        )

        assert [(page.size, page.total) for page in walked] == [(3, 7), (3, 7), (1, 7)]

    async def test_flattening_the_pages_matches_the_item_level_walk(
        self,
        flavor: str,
    ) -> None:
        pages = await _drain_any(
            _positions_of(
                flavor, _RowCursorPositionPages(_row_cursor_isins)
            ).iter_pages(
                _PORTFOLIO,
                page_size=_row_cursor_page_size,
            ),
        )
        flattened = [position.isin for page in pages for position in page.items]

        walked = await _drain_any(
            _positions_of(flavor, _RowCursorPositionPages(_row_cursor_isins)).iter_all(
                _PORTFOLIO,
                page_size=_row_cursor_page_size,
            ),
        )

        assert flattened == [position.isin for position in walked]

    async def test_rejects_caller_preset_paging(self, flavor: str) -> None:
        positions = _positions_of(flavor, _RowCursorPositionPages(_row_cursor_isins))

        with pytest.raises(ValueError, match="iter_all manages pagination"):
            await _drain_any(
                positions.iter_pages(
                    _PORTFOLIO,
                    filters=PositionListFilters(paging=Paging(page_offset=5)),
                ),
            )

    async def test_an_empty_page_ends_a_walk_the_total_never_ends(
        self,
        flavor: str,
    ) -> None:
        pages = _OverstatedTotalPositionPages(["ISIN1", "ISIN2"], claimed_total=99)

        walked = await _drain_any(
            _positions_of(flavor, pages).iter_pages(_PORTFOLIO, page_size=2),
        )

        assert pages.offsets == [1, 3]
        assert [[position.isin for position in page.items] for page in walked] == [
            ["ISIN1", "ISIN2"],
        ]

    async def test_a_listing_ending_on_a_page_boundary_yields_no_empty_page(
        self,
        flavor: str,
    ) -> None:
        positions = _positions_of(
            flavor,
            _RowCursorPositionPages(["ISIN1", "ISIN2", "ISIN3", "ISIN4"]),
        )

        walked = await _drain_any(positions.iter_pages(_PORTFOLIO, page_size=2))

        assert [[position.isin for position in page.items] for page in walked] == [
            ["ISIN1", "ISIN2"],
            ["ISIN3", "ISIN4"],
        ]

    async def test_account_scoped_iteration_reads_the_account_path(
        self,
        flavor: str,
    ) -> None:
        pages = _RowCursorPositionPages(["ISIN1"])

        await _drain_any(
            _positions_of(flavor, pages).iter_pages(
                _PORTFOLIO,
                account_number="ACC-99",
                page_size=1,
            ),
        )

        account_path = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/account/ACC-99/positions"
        assert set(pages.paths) == {account_path}
