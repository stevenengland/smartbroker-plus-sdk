"""Tests for SmartbrokerClient wiring of LoggingTransport.

Verifies that ``SmartbrokerClient`` wraps the owned ``httpx.Client``
construction site with ``LoggingTransport(httpx.HTTPTransport())`` and
leaves user-supplied clients untouched.
"""

from __future__ import annotations

import httpx

from smartbroker_plus_sdk._client import SmartbrokerClient
from smartbroker_plus_sdk._transport._logging_transport import LoggingTransport

_BASE_URL = "https://api.example.com"
_TOKEN_URL = "https://auth.example.com/token"


def _internal_transport(client: httpx.Client) -> object:
    return getattr(client, "_transport")


class TestOwnedClientWrap:
    def test_owned_client_uses_logging_transport(self) -> None:
        client = SmartbrokerClient(
            base_url=_BASE_URL,
            token_url=_TOKEN_URL,
        )
        try:
            transport = _internal_transport(client._httpx)
            assert isinstance(transport, LoggingTransport)
        finally:
            client._httpx.close()


class TestUserSuppliedClientUnwrapped:
    def test_user_client_transport_not_replaced(self) -> None:
        sentinel = httpx.HTTPTransport()
        user_client = httpx.Client(transport=sentinel)
        try:
            SmartbrokerClient(
                base_url=_BASE_URL,
                token_url=_TOKEN_URL,
                httpx_client=user_client,
            )
            assert _internal_transport(user_client) is sentinel
        finally:
            user_client.close()
