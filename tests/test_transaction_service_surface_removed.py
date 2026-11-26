"""The transaction-service client is gone from every namespace and both clients.

The TAN transaction service retires with the second factor's move into the
login. Its models and the ``transactions`` resource are deleted outright, so
a leftover use fails with ``ImportError`` / ``AttributeError`` instead of
reaching an endpoint that no longer answers. Account transactions are a
different resource and stay.
"""

import importlib

import httpx
import pytest

from smartbroker_plus_sdk import AsyncSmartbrokerClient, SmartbrokerClient

_PUBLIC_MODULES = (
    "smartbroker_plus_sdk",
    "smartbroker_plus_sdk.account",
)

_REMOVED_EXPORTS = (
    "Transaction",
    "TransactionDetail",
    "TransactionDetailType",
    "TransactionMode",
    "TransactionStatus",
    "TransactionStatusValue",
)

_REMOVED_CLIENT_ATTRIBUTE = "transactions"
_KEPT_CLIENT_ATTRIBUTE = "account_transactions"

_BASE_URL = "https://api.example.test"
_TOKEN_URL = "https://auth.example.test/token"


@pytest.mark.parametrize("module_name", _PUBLIC_MODULES)
@pytest.mark.parametrize("name", _REMOVED_EXPORTS)
def test_removed_model_is_not_exported(module_name: str, name: str) -> None:
    module = importlib.import_module(module_name)

    assert not hasattr(module, name)
    assert name not in module.__all__


def test_sync_client_has_no_transactions_resource() -> None:
    with httpx.Client() as http_client:
        client = SmartbrokerClient(_BASE_URL, _TOKEN_URL, httpx_client=http_client)

        assert not hasattr(client, _REMOVED_CLIENT_ATTRIBUTE)
        assert hasattr(client, _KEPT_CLIENT_ATTRIBUTE)


@pytest.mark.asyncio()
async def test_async_client_has_no_transactions_resource() -> None:
    async with httpx.AsyncClient() as http_client:
        client = AsyncSmartbrokerClient(_BASE_URL, _TOKEN_URL, httpx_client=http_client)

        assert not hasattr(client, _REMOVED_CLIENT_ATTRIBUTE)
        assert hasattr(client, _KEPT_CLIENT_ATTRIBUTE)
