"""The 2FA surface is gone from every public namespace and from both clients.

A removed name fails loudly — ``ImportError`` / ``AttributeError`` for an
export or a client attribute, ``TypeError`` for the constructor argument —
so an upgrading caller finds every leftover use instead of a silent no-op.
"""

import importlib
from typing import Any

import httpx
import pytest

from smartbroker_plus_sdk import AsyncSmartbrokerClient, SmartbrokerClient

_PUBLIC_MODULES = (
    "smartbroker_plus_sdk",
    "smartbroker_plus_sdk.account",
    "smartbroker_plus_sdk.exceptions",
)

_REMOVED_EXPORTS = (
    "TwoFactorClient",
    "AsyncTwoFactorClient",
    "TwoFactorTokenSource",
    "AsyncTwoFactorTokenSource",
    "TwoFactorError",
    "TwoFactorCause",
    "TwoFactorTokenExpiredError",
    "TwoFactorApprovalTimeoutError",
    "TwoFactorAuthFailedError",
    "InteractiveApprovalRequired",
    "Token",
    "TokenStatus",
    "ApprovalRequiredError",
)

_REMOVED_CLIENT_ATTRIBUTES = ("two_factor", "set_two_factor_source")

_BASE_URL = "https://api.example.test"
_TOKEN_URL = "https://auth.example.test/token"


@pytest.mark.parametrize("module_name", _PUBLIC_MODULES)
@pytest.mark.parametrize("name", _REMOVED_EXPORTS)
def test_removed_name_is_not_exported(module_name: str, name: str) -> None:
    module = importlib.import_module(module_name)

    assert not hasattr(module, name)
    assert name not in module.__all__


@pytest.mark.parametrize("attribute", _REMOVED_CLIENT_ATTRIBUTES)
def test_sync_client_has_no_two_factor_entry_point(attribute: str) -> None:
    with httpx.Client() as http_client:
        client = SmartbrokerClient(_BASE_URL, _TOKEN_URL, httpx_client=http_client)
        assert not hasattr(client, attribute)


@pytest.mark.parametrize("attribute", _REMOVED_CLIENT_ATTRIBUTES)
@pytest.mark.asyncio()
async def test_async_client_has_no_two_factor_entry_point(attribute: str) -> None:
    async with httpx.AsyncClient() as http_client:
        client = AsyncSmartbrokerClient(_BASE_URL, _TOKEN_URL, httpx_client=http_client)
        assert not hasattr(client, attribute)


def _construct(client_class: Any, http_client: Any) -> None:
    client_class(
        _BASE_URL,
        _TOKEN_URL,
        httpx_client=http_client,
        token_service_base="/elsewhere/api/v1",
    )


def test_sync_constructor_rejects_token_service_base() -> None:
    with httpx.Client() as http_client:
        with pytest.raises(TypeError):
            _construct(SmartbrokerClient, http_client)


@pytest.mark.asyncio()
async def test_async_constructor_rejects_token_service_base() -> None:
    async with httpx.AsyncClient() as http_client:
        with pytest.raises(TypeError):
            _construct(AsyncSmartbrokerClient, http_client)
