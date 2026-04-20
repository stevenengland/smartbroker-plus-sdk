"""Tests for _client_factory — verifies context options reach the httpx client."""

from smartbroker_plus_api._cli._client_factory import make_client_no_auth
from smartbroker_plus_api._cli._context import CliContext
from smartbroker_plus_api._cli._account_resolver import ResolvedAccount


_BASE = "http://api.example.com"
_TOKEN_URL = "http://auth.example.com/protocol/openid-connect/token"
_CLIENT_ID = "test-client"


def _make_ctx(timeout: float = 30.0) -> CliContext:
    return CliContext(
        base_url=_BASE,
        auth_base_url=_BASE,
        client_id=_CLIENT_ID,
        timeout=timeout,
    )


def _make_account() -> ResolvedAccount:
    return ResolvedAccount(base_url=_BASE, client_id=_CLIENT_ID)


class TestMakeClientNoAuthTimeout:
    def test_default_timeout_is_propagated(self) -> None:
        ctx = _make_ctx(timeout=30.0)
        client = make_client_no_auth(ctx, _make_account())
        assert client._httpx.timeout.read == 30.0

    def test_custom_timeout_is_propagated(self) -> None:
        ctx = _make_ctx(timeout=60.0)
        client = make_client_no_auth(ctx, _make_account())
        assert client._httpx.timeout.read == 60.0
