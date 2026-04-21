"""Tests for the Tradeability resource."""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import cast

import httpx
import pytest
from mockito import any as any_arg
from mockito import mock, verify, when

from smartbroker_plus_api import Tradeability

# ApiVersion has no public counterpart; retained as internal import per public-surface exception rule (see issue #45).
from smartbroker_plus_api._models._common import ApiVersion
from smartbroker_plus_api._resources._tradeability import (
    AsyncTradeability,
    Tradeability as TradeabilityResource,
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


def _tradeability_json() -> dict[str, object]:
    return {
        "tradeable": True,
        "buy": {
            "authorized": True,
            "tradeable": True,
            "assetDetails": {
                "name": "Nvidia Corp.",
                "isin": "US67066G1040",
                "quotation": "UNIT",
                "instrumentType": "SHARE",
                "isPriipNecessary": False,
                "isKidAvailable": True,
            },
            "riskHints": [],
            "exchanges": [
                {
                    "shortCode": "NAD",
                    "displayName": "NASDAQ",
                    "currencyShortCode": "USD",
                    "models": ["MARKET", "LIMIT"],
                    "validityTypes": ["GOOD_FOR_THE_DAY"],
                }
            ],
            "authorizedReasons": [],
            "tradeableReasons": [],
        },
        "sell": None,
    }


def _make_response(json_body: object) -> httpx.Response:
    return httpx.Response(
        200,
        json=json_body,
        request=httpx.Request("GET", "http://test/"),
    )


def _default_headers() -> dict[str, str]:
    return {"Authorization": "Bearer tok", "X-API-KEY": "key"}


class TestTradeabilitySync:
    """Sync Tradeability resource calls transport with correct paths and params."""

    def test_check_tradeability_calls_v2_path(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v2/portfolios/P-1/tradeability/US67066G1040",
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(_make_response(_tradeability_json()))

        resource = TradeabilityResource(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok"))
        )
        resource.check_tradeability("P-1", "US67066G1040")

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/tradeability/US67066G1040",
            headers=_default_headers(),
            json=None,
            params=None,
        )

    @pytest.mark.parametrize(
        ("flag", "expected"),
        [(True, "true"), (False, "false")],
        ids=["true", "false"],
    )
    def test_check_tradeability_passes_check_portfolio(
        self, flag: bool, expected: str
    ) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_response(_tradeability_json()))

        resource = TradeabilityResource(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok"))
        )
        resource.check_tradeability("P-1", "US67066G1040", check_portfolio=flag)

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/tradeability/US67066G1040",
            headers=_default_headers(),
            json=None,
            params={"checkPortfolio": expected},
        )

    def test_check_tradeability_returns_typed_model(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_response(_tradeability_json()))
        http = HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok"))

        result = TradeabilityResource(http).check_tradeability("P-1", "US67066G1040")

        assert isinstance(result, Tradeability)
        assert result.tradeable is True
        assert result.buy is not None
        assert result.buy.asset_details is not None
        assert result.buy.asset_details.name == "Nvidia Corp."

    def test_account_scoped_calls_correct_path(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v2/portfolios/P-1/account/ACC-99/tradeability/US67066G1040",
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(_make_response(_tradeability_json()))

        resource = TradeabilityResource(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok"))
        )
        resource.check_tradeability("P-1", "US67066G1040", account_id="ACC-99")

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/account/ACC-99/tradeability/US67066G1040",
            headers=_default_headers(),
            json=None,
            params=None,
        )

    def test_account_scoped_passes_check_portfolio(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_response(_tradeability_json()))

        resource = TradeabilityResource(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok"))
        )
        resource.check_tradeability(
            "P-1", "US67066G1040", account_id="ACC-99", check_portfolio=True
        )

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/account/ACC-99/tradeability/US67066G1040",
            headers=_default_headers(),
            json=None,
            params={"checkPortfolio": "true"},
        )

    def test_v1_calls_correct_path_and_params(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/tradeability",
            headers=_default_headers(),
            json=None,
            params={"isin": "US67066G1040"},
        ).thenReturn(_make_response(_tradeability_json()))

        resource = TradeabilityResource(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok"))
        )
        resource.check_tradeability("P-1", "US67066G1040", api_version=ApiVersion.V1)

        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/tradeability",
            headers=_default_headers(),
            json=None,
            params={"isin": "US67066G1040"},
        )

    @pytest.mark.parametrize(
        "api_version",
        [None, ApiVersion.V1],
        ids=["v2-default", "v1-explicit"],
    )
    def test_returns_typed_model(self, api_version: ApiVersion | None) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_response(_tradeability_json()))
        http = HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok"))

        result = TradeabilityResource(http).check_tradeability(
            "P-1", "US67066G1040", api_version=api_version
        )

        assert isinstance(result, Tradeability)
        assert result.tradeable is True

    def test_resource_level_v1_default(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/tradeability",
            headers=_default_headers(),
            json=None,
            params={"isin": "US67066G1040"},
        ).thenReturn(_make_response(_tradeability_json()))

        resource = TradeabilityResource(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok")),
            api_version=ApiVersion.V1,
        )
        resource.check_tradeability("P-1", "US67066G1040")

        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/tradeability",
            headers=_default_headers(),
            json=None,
            params={"isin": "US67066G1040"},
        )

    def test_v1_with_account_id_raises(self) -> None:
        raw = mock(httpx.Client)
        resource = TradeabilityResource(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok"))
        )
        with pytest.raises(ValueError, match="not available in V1"):
            resource.check_tradeability(
                "P-1",
                "US67066G1040",
                account_id="ACC-99",
                api_version=ApiVersion.V1,
            )

    @pytest.mark.parametrize(
        ("resource_version", "per_call_version", "expected_path"),
        [
            (ApiVersion.V2, None, "/v2/portfolios/P-1/tradeability/US67066G1040"),
            (ApiVersion.V1, None, "/v1/portfolios/P-1/orders/tradeability"),
            (ApiVersion.V2, ApiVersion.V1, "/v1/portfolios/P-1/orders/tradeability"),
            (
                ApiVersion.V1,
                ApiVersion.V2,
                "/v2/portfolios/P-1/tradeability/US67066G1040",
            ),
        ],
    )
    def test_version_resolution_precedence(
        self,
        resource_version: ApiVersion,
        per_call_version: ApiVersion | None,
        expected_path: str,
    ) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_response(_tradeability_json()))

        resource = TradeabilityResource(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok")),
            api_version=resource_version,
        )
        resource.check_tradeability("P-1", "US67066G1040", api_version=per_call_version)

        verify(raw).request(
            "GET",
            expected_path,
            headers=_default_headers(),
            json=None,
            params=any_arg(),
        )

    def test_resource_default_v1_with_account_id_raises(self) -> None:
        raw = mock(httpx.Client)
        resource = TradeabilityResource(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok")),
            api_version=ApiVersion.V1,
        )
        with pytest.raises(ValueError, match="not available in V1"):
            resource.check_tradeability("P-1", "US67066G1040", account_id="ACC-99")


@pytest.mark.asyncio
class TestTradeabilityAsync:
    """Async Tradeability resource mirrors sync behavior."""

    async def test_check_tradeability_calls_v2_path(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            "/v2/portfolios/P-1/tradeability/US67066G1040",
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(async_future(_make_response(_tradeability_json())))

        resource = AsyncTradeability(
            AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok"))
        )
        await resource.check_tradeability("P-1", "US67066G1040")

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/tradeability/US67066G1040",
            headers=_default_headers(),
            json=None,
            params=None,
        )

    async def test_check_tradeability_returns_typed_model(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            async_future(_make_response(_tradeability_json()))
        )
        http = AsyncHttpTransport(
            client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok")
        )
        result = await AsyncTradeability(http).check_tradeability("P-1", "US67066G1040")

        assert isinstance(result, Tradeability)
        assert result.tradeable is True

    @pytest.mark.parametrize(
        ("flag", "expected"),
        [(True, "true"), (False, "false")],
        ids=["true", "false"],
    )
    async def test_check_tradeability_passes_check_portfolio(
        self, flag: bool, expected: str
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            async_future(_make_response(_tradeability_json()))
        )

        resource = AsyncTradeability(
            AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok"))
        )
        await resource.check_tradeability("P-1", "US67066G1040", check_portfolio=flag)

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/tradeability/US67066G1040",
            headers=_default_headers(),
            json=None,
            params={"checkPortfolio": expected},
        )

    async def test_account_scoped_calls_correct_path(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            "/v2/portfolios/P-1/account/ACC-99/tradeability/US67066G1040",
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(async_future(_make_response(_tradeability_json())))

        resource = AsyncTradeability(
            AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok"))
        )
        await resource.check_tradeability("P-1", "US67066G1040", account_id="ACC-99")

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/account/ACC-99/tradeability/US67066G1040",
            headers=_default_headers(),
            json=None,
            params=None,
        )

    async def test_account_scoped_passes_check_portfolio(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            async_future(_make_response(_tradeability_json()))
        )

        resource = AsyncTradeability(
            AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok"))
        )
        await resource.check_tradeability(
            "P-1", "US67066G1040", account_id="ACC-99", check_portfolio=True
        )

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/account/ACC-99/tradeability/US67066G1040",
            headers=_default_headers(),
            json=None,
            params={"checkPortfolio": "true"},
        )

    async def test_v1_calls_correct_path_and_params(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/tradeability",
            headers=_default_headers(),
            json=None,
            params={"isin": "US67066G1040"},
        ).thenReturn(async_future(_make_response(_tradeability_json())))

        resource = AsyncTradeability(
            AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok"))
        )
        await resource.check_tradeability(
            "P-1", "US67066G1040", api_version=ApiVersion.V1
        )

        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/tradeability",
            headers=_default_headers(),
            json=None,
            params={"isin": "US67066G1040"},
        )

    @pytest.mark.parametrize(
        "api_version",
        [None, ApiVersion.V1],
        ids=["v2-default", "v1-explicit"],
    )
    async def test_returns_typed_model(self, api_version: ApiVersion | None) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            async_future(_make_response(_tradeability_json()))
        )
        http = AsyncHttpTransport(
            client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok")
        )
        result = await AsyncTradeability(http).check_tradeability(
            "P-1", "US67066G1040", api_version=api_version
        )

        assert isinstance(result, Tradeability)
        assert result.tradeable is True

    async def test_v1_with_account_id_raises(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        resource = AsyncTradeability(
            AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok"))
        )
        with pytest.raises(ValueError, match="not available in V1"):
            await resource.check_tradeability(
                "P-1",
                "US67066G1040",
                account_id="ACC-99",
                api_version=ApiVersion.V1,
            )


class TestTradeabilityPathSafety:
    """Path segments are validated before URL interpolation."""

    @pytest.mark.parametrize(
        "bad_id",
        ["../admin", "P-1/../../secret", "P 1", "", "P\x001"],
    )
    def test_rejects_malicious_portfolio_id(self, bad_id: str) -> None:
        raw = mock(httpx.Client)
        resource = TradeabilityResource(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok"))
        )
        with pytest.raises(ValueError, match="portfolio_id.*invalid characters"):
            resource.check_tradeability(bad_id, "US67066G1040")

    @pytest.mark.parametrize(
        "bad_isin",
        ["../evil", "US 123", ""],
    )
    def test_rejects_malicious_isin(self, bad_isin: str) -> None:
        raw = mock(httpx.Client)
        resource = TradeabilityResource(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok"))
        )
        with pytest.raises(ValueError, match="isin.*invalid characters"):
            resource.check_tradeability("P-1", bad_isin)

    def test_rejects_malicious_account_id(self) -> None:
        raw = mock(httpx.Client)
        resource = TradeabilityResource(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok"))
        )
        with pytest.raises(ValueError, match="account_id.*invalid characters"):
            resource.check_tradeability("P-1", "US67066G1040", account_id="../evil")
