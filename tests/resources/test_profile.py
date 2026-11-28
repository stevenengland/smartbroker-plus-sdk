"""Wire-level tests for ``client.profile``, sync and async."""

import pytest

from smartbroker_plus_sdk import CustomerProfileAccountNumbers
from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._public_client import (
    BASE_URL,
    async_wire_client,
    wire_client,
)
from tests._wire_shapes import (
    account_numbers_json,
)

_ACCOUNT_NUMBERS_PATH = f"{B2B}/profiles/me/account-numbers"
_ACCOUNT_NUMBERS_URL = f"{BASE_URL}{_ACCOUNT_NUMBERS_PATH}"


async def _get_account_numbers(
    flavour: str,
) -> tuple[CustomerProfileAccountNumbers, FakeBroker]:
    broker = FakeBroker()
    broker.on("GET", _ACCOUNT_NUMBERS_PATH, json=account_numbers_json())
    if flavour == "sync":
        return wire_client(broker).profile.get_account_numbers(), broker
    return await async_wire_client(broker).profile.get_account_numbers(), broker


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", ["sync", "async"])
class TestGetAccountNumbers:
    """``profile.get_account_numbers`` reads the caller's own profile."""

    async def test_sends_get_to_account_numbers_endpoint(self, flavour: str) -> None:
        _, broker = await _get_account_numbers(flavour)

        assert [(request.method, str(request.url)) for request in broker.requests] == [
            ("GET", _ACCOUNT_NUMBERS_URL),
        ]

    async def test_returns_parsed_account_numbers(self, flavour: str) -> None:
        result, _ = await _get_account_numbers(flavour)

        assert result == CustomerProfileAccountNumbers.model_validate(
            account_numbers_json()
        )
        assert result.customer_number == "CU-999"
