"""Tests for _client_factory — verifies context options reach the httpx client."""

from smartbroker_plus_sdk._cli._client_factory import make_client_no_auth
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._account_resolver import ResolvedAccount

_BASE = "http://api.example.com"
_CLIENT_ID = "test-client"
_SAND_TOKEN_URL = (
    "https://auth.sand.paas.winning.wocio.de/realms/smartbroker"
    "/protocol/openid-connect/token"
)


def _make_ctx(timeout: float = 30) -> CliContext:
    return CliContext(
        base_url=_BASE,
        environment="sand",
        client_id=_CLIENT_ID,
        timeout=timeout,
    )


def _make_account() -> ResolvedAccount:
    return ResolvedAccount(base_url=_BASE, client_id=_CLIENT_ID)


class TestMakeClientNoAuthTimeout:
    def test_default_timeout_is_propagated(self) -> None:
        ctx = _make_ctx(timeout=30)
        client = make_client_no_auth(ctx, _make_account())
        assert client._httpx.timeout.read == 30

    def test_custom_timeout_is_propagated(self) -> None:
        ctx = _make_ctx(timeout=60)
        client = make_client_no_auth(ctx, _make_account())
        assert client._httpx.timeout.read == 60

    def test_token_url_derived_from_environment(self) -> None:
        ctx = _make_ctx()
        client = make_client_no_auth(ctx, _make_account())
        assert client._oauth._token_url == _SAND_TOKEN_URL
