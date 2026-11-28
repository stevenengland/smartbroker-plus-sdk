"""Wire-level tests for ``client.exchange_mapping``, sync and async."""

import httpx
import pytest

from smartbroker_plus_sdk import ExchangeMapping, ExchangeMappingList
from smartbroker_plus_sdk.exceptions import SmartbrokerApiError
from tests._exchange_mapping_fixtures import (
    list_json,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._public_client import (
    BASE_URL,
    async_wire_client,
    wire_client,
)

_LIST_PATH = "/trading/api/v1/exchangeMappingList"
_LIST_URL = f"{BASE_URL}{_LIST_PATH}"


def _listing() -> FakeBroker:
    broker = FakeBroker()
    broker.on("GET", _LIST_PATH, json=list_json())
    return broker


def _failing(status_code: int) -> FakeBroker:
    broker = FakeBroker()
    broker.on(
        "GET",
        _LIST_PATH,
        status=status_code,
        json={"status": status_code, "title": "Error", "detail": "some error"},
    )
    return broker


async def _list(flavour: str, broker: FakeBroker) -> ExchangeMappingList:
    if flavour == "sync":
        return wire_client(broker).exchange_mapping.list()
    return await async_wire_client(broker).exchange_mapping.list()


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", ["sync", "async"])
class TestExchangeMappingList:
    """``exchange_mapping.list`` fetches the vendor's exchange naming table."""

    async def test_sends_bare_get_to_list_endpoint(self, flavour: str) -> None:
        broker = _listing()

        await _list(flavour, broker)

        sent = broker.requests
        assert [(request.method, str(request.url)) for request in sent] == [
            ("GET", _LIST_URL),
        ]
        assert sent[0].content == b""

    async def test_returns_exchange_mapping_list(self, flavour: str) -> None:
        result = await _list(flavour, _listing())

        assert isinstance(result, ExchangeMappingList)

    async def test_entries_are_exchange_mapping_instances(self, flavour: str) -> None:
        result = await _list(flavour, _listing())

        assert len(result.entries) == 1
        assert isinstance(result.entries[0], ExchangeMapping)

    async def test_entry_fields_parsed(self, flavour: str) -> None:
        result = await _list(flavour, _listing())

        entry = result.entries[0]
        assert entry.coperitus_naming == "NAD"
        assert entry.ariva_naming == "NASDAQ"
        assert entry.name == "NASDAQ (US)"

    async def test_vendor_error_raises_smartbroker_api_error(
        self, flavour: str
    ) -> None:
        with pytest.raises(SmartbrokerApiError):
            await _list(flavour, _failing(422))

    async def test_vendor_error_does_not_leak_httpx(self, flavour: str) -> None:
        with pytest.raises(SmartbrokerApiError) as exc_info:
            await _list(flavour, _failing(422))
        assert not isinstance(exc_info.value, httpx.HTTPStatusError)
