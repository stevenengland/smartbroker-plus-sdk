"""Dispatch tests for the Profile resource.

Verifies that ``Profile`` / ``AsyncProfile`` forward the descriptor
produced by ``build_get_account_numbers_request`` to the transport
unchanged. Behavior of the descriptor itself lives in
``tests/resources/test_profile_requests.py``.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import cast

import pytest
from mockito import mock, verify, when

from smartbroker_plus_api import CustomerProfileAccountNumbers
from smartbroker_plus_api._resources._profile import AsyncProfile, Profile
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from tests.transport.conftest import async_future


def _profile_model() -> CustomerProfileAccountNumbers:
    return CustomerProfileAccountNumbers.model_validate(
        {
            "accountNumber": "8904485001",
            "custodyAccountNumber": "123456789",
            "customerNumber": "CU-999",
        }
    )


class TestProfileSync:
    """Sync dispatch forwards descriptor fields to ``HttpTransport``."""

    def test_get_account_numbers_forwards_to_transport(self) -> None:
        http = mock(HttpTransport)
        expected = _profile_model()
        when(http).request(
            "GET",
            "/v1/profiles/me/account-numbers",
            response_model=CustomerProfileAccountNumbers,
        ).thenReturn(expected)

        result = Profile(cast(HttpTransport, http)).get_account_numbers()

        assert result is expected
        verify(http).request(
            "GET",
            "/v1/profiles/me/account-numbers",
            response_model=CustomerProfileAccountNumbers,
        )


@pytest.mark.asyncio
class TestProfileAsync:
    """Async dispatch forwards descriptor fields to ``AsyncHttpTransport``."""

    async def test_get_account_numbers_forwards_to_transport(self) -> None:
        http = mock(AsyncHttpTransport)
        expected = _profile_model()
        when(http).request(
            "GET",
            "/v1/profiles/me/account-numbers",
            response_model=CustomerProfileAccountNumbers,
        ).thenReturn(async_future(expected))

        result = await AsyncProfile(
            cast(AsyncHttpTransport, http)
        ).get_account_numbers()

        assert result is expected
        verify(http).request(
            "GET",
            "/v1/profiles/me/account-numbers",
            response_model=CustomerProfileAccountNumbers,
        )
