"""Tests for the Profile resource."""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api import CustomerProfileAccountNumbers
from smartbroker_plus_api._resources._profile import AsyncProfile, Profile
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_api._transport._auth_policy import (
    ApiKeyBearerPolicy,
    AsyncApiKeyBearerPolicy,
)
from tests.transport.conftest import async_future


def _profile_json() -> dict[str, object]:
    return {
        "accountNumber": "8904485001",
        "custodyAccountNumber": "123456789",
        "customerNumber": "CU-999",
    }


def _make_response() -> httpx.Response:
    return httpx.Response(
        200,
        json=_profile_json(),
        request=httpx.Request("GET", "http://test/v1/profiles/me/account-numbers"),
    )


def _default_headers() -> dict[str, str]:
    return {"Authorization": "Bearer tok", "X-API-KEY": "key"}


class _SyncAdapter:
    def __init__(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_response())
        self.resource = Profile(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok")),
        )
        self.raw_client = raw

    async def get_account_numbers(self) -> CustomerProfileAccountNumbers:
        return self.resource.get_account_numbers()


class _AsyncAdapter:
    def __init__(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(async_future(_make_response()))
        self.resource = AsyncProfile(
            AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok")),
        )
        self.raw_client = raw

    async def get_account_numbers(self) -> CustomerProfileAccountNumbers:
        return await self.resource.get_account_numbers()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_adapter",
    [_SyncAdapter, _AsyncAdapter],
    ids=["sync", "async"],
)
class TestProfileResource:
    """Sync and async Profile resource calls transport correctly."""

    async def test_get_account_numbers_calls_correct_path(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        await adapter.get_account_numbers()

        verify(adapter.raw_client).request(
            "GET",
            "/v1/profiles/me/account-numbers",
            headers=_default_headers(),
            json=None,
            params=None,
        )

    async def test_get_account_numbers_returns_model(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        result = await adapter.get_account_numbers()

        assert isinstance(result, CustomerProfileAccountNumbers)
        assert result.account_number == "8904485001"
        assert result.custody_account_number == "123456789"
        assert result.customer_number == "CU-999"
