"""Wire-level tests for ``client.tradeability``, sync and async."""

from dataclasses import dataclass
from typing import Optional

import httpx
import pytest

from smartbroker_plus_sdk import ApiVersion, Tradeability
from tests._fake_broker import (
    FakeBroker,
)
from tests._public_client import (
    async_wire_client,
    wire_client,
)

_PID = "P-1"
_ISIN = "US67066G1040"
_V2_PATH = f"/b2b/api/v2/portfolios/{_PID}/tradeability/{_ISIN}"
_V2_ACCOUNT_PATH = f"/b2b/api/v2/portfolios/{_PID}/account/ACC-99/tradeability/{_ISIN}"
_V1_PATH = f"/b2b/api/v1/portfolios/{_PID}/orders/tradeability"


def _tradeability_json() -> dict[str, object]:
    return {
        "tradeable": True,
        "buy": {
            "authorized": True,
            "tradeable": True,
            "assetDetails": {
                "name": "Nvidia Corp.",
                "isin": _ISIN,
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


@dataclass(frozen=True)
class _Call:
    portfolio_id: str = _PID
    isin: str = _ISIN
    check_portfolio: Optional[bool] = None
    account_id: Optional[str] = None
    api_version: Optional[ApiVersion] = None


async def _check(
    flavour: str,
    call: Optional[_Call] = None,
) -> tuple[Tradeability, list[httpx.Request]]:
    call = call or _Call()
    broker = FakeBroker()
    for path in (_V2_PATH, _V2_ACCOUNT_PATH, _V1_PATH):
        broker.on("GET", path, json=_tradeability_json())
    sent = broker.requests
    if flavour == "sync":
        result = wire_client(broker).tradeability.check_tradeability(
            call.portfolio_id,
            call.isin,
            check_portfolio=call.check_portfolio,
            account_id=call.account_id,
            api_version=call.api_version,
        )
        return result, sent
    async_result = await async_wire_client(broker).tradeability.check_tradeability(
        call.portfolio_id,
        call.isin,
        check_portfolio=call.check_portfolio,
        account_id=call.account_id,
        api_version=call.api_version,
    )
    return async_result, sent


_SentShape = tuple[str, str, dict[str, str]]


def _sent_shape(sent: list[httpx.Request]) -> list[_SentShape]:
    return [
        (request.method, request.url.path, dict(request.url.params)) for request in sent
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", ["sync", "async"])
class TestCheckTradeabilityV2:
    """V2 is the default version: ISIN in the path, account optional."""

    async def test_default_path_has_no_query(self, flavour: str) -> None:
        _, sent = await _check(flavour)

        assert _sent_shape(sent) == [("GET", _V2_PATH, {})]

    async def test_explicit_v2_matches_default(self, flavour: str) -> None:
        _, sent = await _check(flavour, _Call(api_version=ApiVersion.V2))

        assert _sent_shape(sent) == [("GET", _V2_PATH, {})]

    async def test_returns_parsed_tradeability(self, flavour: str) -> None:
        result, _ = await _check(flavour)

        assert result == Tradeability.model_validate(_tradeability_json())
        assert result.tradeable is True

    @pytest.mark.parametrize(
        ("check_portfolio", "expected"),
        [(True, "true"), (False, "false")],
    )
    async def test_check_portfolio_is_sent_as_query(
        self, flavour: str, check_portfolio: bool, expected: str
    ) -> None:
        _, sent = await _check(flavour, _Call(check_portfolio=check_portfolio))

        assert _sent_shape(sent) == [
            ("GET", _V2_PATH, {"checkPortfolio": expected}),
        ]

    async def test_account_id_scopes_the_path(self, flavour: str) -> None:
        _, sent = await _check(flavour, _Call(account_id="ACC-99"))

        assert _sent_shape(sent) == [("GET", _V2_ACCOUNT_PATH, {})]

    async def test_account_scoped_with_check_portfolio(self, flavour: str) -> None:
        _, sent = await _check(
            flavour, _Call(account_id="ACC-99", check_portfolio=True)
        )

        assert _sent_shape(sent) == [
            ("GET", _V2_ACCOUNT_PATH, {"checkPortfolio": "true"}),
        ]


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", ["sync", "async"])
class TestCheckTradeabilityV1:
    """V1 is the legacy path: ISIN in the query, no account scope."""

    async def test_isin_is_sent_as_query(self, flavour: str) -> None:
        result, sent = await _check(flavour, _Call(api_version=ApiVersion.V1))

        assert _sent_shape(sent) == [("GET", _V1_PATH, {"isin": _ISIN})]
        assert isinstance(result, Tradeability)

    async def test_check_portfolio_follows_isin(self, flavour: str) -> None:
        _, sent = await _check(
            flavour, _Call(api_version=ApiVersion.V1, check_portfolio=False)
        )

        assert sent[0].url.query == f"isin={_ISIN}&checkPortfolio=false".encode()

    async def test_account_id_is_rejected_before_sending(self, flavour: str) -> None:
        with pytest.raises(ValueError, match="not available in V1"):
            await _check(flavour, _Call(api_version=ApiVersion.V1, account_id="ACC-99"))


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", ["sync", "async"])
class TestCheckTradeabilityPathSafety:
    """Path segments are validated before anything is sent."""

    @pytest.mark.parametrize(
        "bad_id",
        ["../admin", "P-1/../../secret", "P 1", "", "P\x001"],
    )
    async def test_rejects_malicious_portfolio_id(
        self, flavour: str, bad_id: str
    ) -> None:
        with pytest.raises(ValueError, match="portfolio_id.*invalid characters"):
            await _check(flavour, _Call(portfolio_id=bad_id))

    @pytest.mark.parametrize("bad_isin", ["../evil", "US 123", ""])
    async def test_rejects_malicious_isin(self, flavour: str, bad_isin: str) -> None:
        with pytest.raises(ValueError, match="isin.*invalid characters"):
            await _check(flavour, _Call(isin=bad_isin))

    async def test_rejects_malicious_account_id(self, flavour: str) -> None:
        with pytest.raises(ValueError, match="account_id.*invalid characters"):
            await _check(flavour, _Call(account_id="../evil"))
