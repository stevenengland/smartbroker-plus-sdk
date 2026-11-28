"""Wire-level tests for ``client.marketstate``, sync and async."""

import pytest

from smartbroker_plus_sdk import Marketstate
from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._public_client import (
    BASE_URL,
    async_wire_client,
    wire_client,
)

_ISIN = "DE000A0KRJS4"
_MARKETSTATE_PATH = f"{B2B}/marketstate"


def _marketstate_json() -> dict[str, object]:
    return {
        "isin": _ISIN,
        "sourceId": "src-1",
        "currency": "EUR",
        "quotationType": "REALTIME",
        "quality": "GOOD",
        "bid": {
            "value": 45678.9,
            "quantity": 0.5,
            "datetime": "2024-04-15T12:00:01Z",
        },
        "ask": {
            "value": 45679.0,
            "quantity": 0.5,
            "datetime": "2024-04-15T12:00:01Z",
        },
    }


def _broker() -> FakeBroker:
    broker = FakeBroker()
    broker.on("GET", _MARKETSTATE_PATH, json=_marketstate_json())
    return broker


async def _get_crypto_prices(
    flavour: str,
    broker: FakeBroker,
    isin: str = _ISIN,
) -> Marketstate:
    if flavour == "sync":
        return wire_client(broker).marketstate.get_crypto_prices(isin)
    return await async_wire_client(broker).marketstate.get_crypto_prices(isin)


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", ["sync", "async"])
class TestGetCryptoPrices:
    """``marketstate.get_crypto_prices`` queries one ISIN's quote."""

    async def test_sends_isin_as_query_parameter(self, flavour: str) -> None:
        broker = _broker()

        await _get_crypto_prices(flavour, broker)

        assert [(request.method, str(request.url)) for request in broker.requests] == [
            ("GET", f"{BASE_URL}/b2b/api/v1/marketstate?isin={_ISIN}"),
        ]

    async def test_returns_parsed_marketstate(self, flavour: str) -> None:
        result = await _get_crypto_prices(flavour, _broker())

        assert result == Marketstate.model_validate(_marketstate_json())
        assert result.bid is not None
        assert result.bid.value == pytest.approx(45678.9)

    @pytest.mark.parametrize(
        "bad_isin",
        [
            pytest.param("", id="empty"),
            pytest.param("   ", id="whitespace-only"),
            pytest.param("DE 000A0KRJS4", id="space-in"),
            pytest.param("DE/000A0KRJS4", id="slash"),
            pytest.param("DE\n000A0KRJS4", id="newline"),
            pytest.param("../evil", id="traversal"),
        ],
    )
    async def test_rejects_invalid_isin_before_sending(
        self, flavour: str, bad_isin: str
    ) -> None:
        broker = _broker()

        with pytest.raises(ValueError, match="isin"):
            await _get_crypto_prices(flavour, broker, bad_isin)
        assert broker.requests == []
