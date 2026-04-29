"""Tests for _client_factory — verifies context options reach the httpx client."""

import time
from pathlib import Path

from mockito import when

import smartbroker_plus_sdk._cli._client_factory as client_factory_mod
from smartbroker_plus_sdk import CachedToken, FileTokenCache
from smartbroker_plus_sdk._auth._environments import AuthEndpoints
from smartbroker_plus_sdk._cli._client_factory import make_client_no_auth
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._account_resolver import ResolvedAccount

_BASE = "http://api.example.com"
_CLIENT_ID = "test-client"
_SAND_TOKEN_URL = (
    "https://auth.sand.paas.winning.wocio.de/realms/smartbroker"
    "/protocol/openid-connect/token"
)
_SENTINEL_ENDPOINTS = AuthEndpoints(
    token_url="https://sentinel.example/token",
    auth_url="https://sentinel.example/auth",
    logout_url="https://sentinel.example/logout",
    api_base_url="https://sentinel.example",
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


class TestMakeClientTokenUrl:
    def test_token_url_comes_from_resolve(self, tmp_path: Path) -> None:
        when(client_factory_mod)._resolve_endpoints_or_raise(...).thenReturn(
            _SENTINEL_ENDPOINTS,
        )
        account = _make_account()
        when(client_factory_mod).resolve_account(...).thenReturn(account)
        cache = FileTokenCache(tmp_path)
        cache.save(
            f"{_BASE}|{_CLIENT_ID}",
            CachedToken(
                access_token="acc",
                refresh_token="ref",
                expires_at=time.time() + 3600,
            ),
        )
        when(client_factory_mod).build_file_cache(...).thenReturn(cache)

        client = client_factory_mod.make_client(_make_ctx())

        assert client._oauth._token_url == _SENTINEL_ENDPOINTS.token_url
