"""Tests for the Positions resource."""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import Optional, cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api import (
    Positions as PositionsModel,
    PositionListFilters,
    SortDirection,
)
from smartbroker_plus_api._resources._positions import (
    AsyncPositions,
    Positions,
)
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_api._transport._auth_policy import (
    ApiKeyBearerPolicy,
    AsyncApiKeyBearerPolicy,
)
from tests.transport.conftest import async_future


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


def _default_headers() -> dict[str, str]:
    return {"Authorization": "Bearer tok", "X-API-KEY": "key"}


class _SyncAdapter:
    """Thin wrapper turning sync calls into awaitable results."""

    def __init__(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_response(_positions_json()))
        self.resource = Positions(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok")),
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
        account_id: str,
        filters: Optional[PositionListFilters] = None,
    ) -> PositionsModel:
        return self.resource.get_positions_for_account(
            portfolio_id,
            account_id,
            filters=filters,
        )


class _AsyncAdapter:
    """Thin wrapper preserving the async call path."""

    def __init__(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            async_future(_make_response(_positions_json())),
        )
        self.resource = AsyncPositions(
            AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok")),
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
        account_id: str,
        filters: Optional[PositionListFilters] = None,
    ) -> PositionsModel:
        return await self.resource.get_positions_for_account(
            portfolio_id,
            account_id,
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
            "/v1/portfolios/P-1/positions",
            headers=_default_headers(),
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
            page_offset=0,
            page_size=20,
            sort_direction=SortDirection.DESC,
            sort_columns=["units"],
        )
        await adapter.get_positions("P-1", filters=filters)

        verify(adapter.raw_client).request(
            "GET",
            "/v1/portfolios/P-1/positions",
            headers=_default_headers(),
            json=None,
            params={
                "pageOffset": "0",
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
            "/v1/portfolios/P-1/account/ACC-99/positions",
            headers=_default_headers(),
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
            page_offset=1,
            page_size=10,
            sort_direction=SortDirection.ASC,
        )
        await adapter.get_positions_for_account(
            "P-1",
            "ACC-99",
            filters=filters,
        )

        verify(adapter.raw_client).request(
            "GET",
            "/v1/portfolios/P-1/account/ACC-99/positions",
            headers=_default_headers(),
            json=None,
            params={
                "pageOffset": "1",
                "pageSize": "10",
                "sortDirection": "ASC",
            },
        )


class TestPositionsPathSafety:
    """Path segments are validated before URL interpolation."""

    @pytest.mark.parametrize(
        "bad_id",
        ["../admin", "P-1/../../secret", "P 1", "", "P\x001", "P-1\n", "P-1\t"],
    )
    def test_rejects_malicious_portfolio_id(self, bad_id: str) -> None:
        raw = mock(httpx.Client)
        resource = Positions(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok"))
        )
        with pytest.raises(ValueError, match="portfolio_id.*invalid characters"):
            resource.get_positions(bad_id)

    @pytest.mark.parametrize(
        "bad_id",
        ["../evil", "ACC 99", ""],
    )
    def test_rejects_malicious_account_id(self, bad_id: str) -> None:
        raw = mock(httpx.Client)
        resource = Positions(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok"))
        )
        with pytest.raises(ValueError, match="account_id.*invalid characters"):
            resource.get_positions_for_account("P-1", bad_id)


class TestPositionListFiltersValidation:
    """PositionListFilters rejects invalid pagination values at construction."""

    @pytest.mark.parametrize(
        "page_offset,page_size,match",
        [
            (-1, None, "page_offset"),
            (None, 0, "page_size"),
        ],
    )
    def test_invalid_pagination_raises(
        self,
        page_offset: int | None,
        page_size: int | None,
        match: str,
    ) -> None:
        with pytest.raises(ValueError, match=match):
            PositionListFilters(page_offset=page_offset, page_size=page_size)

    def test_valid_pagination(self) -> None:
        f = PositionListFilters(page_offset=0, page_size=1)
        assert f.page_offset == 0
        assert f.page_size == 1
        f2 = PositionListFilters()
        assert f2.page_offset is None
        assert f2.page_size is None
