"""Network-boundary integration tests for the CLI's bearer refresh.

These tests drive real CLI commands through the genuine refresh path,
stubbing only the httpx client (the network boundary). They prove an
expired bearer is refreshed before an order request (PRD #337 User Story 1)
and exercise the real ``make_client_no_auth`` plus per-account endpoint
resolution on ``auth refresh``.
"""

import time
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest
from mockito import when

import smartbroker_plus_sdk._cli._client_factory as client_factory_mod
from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferences,
    CredentialPreferencesStore,
)
from smartbroker_plus_sdk import ActiveCredential
from smartbroker_plus_sdk import ActiveCredentialStore
from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._cli._app import app

_BASE_URL = "http://api.example.com"
_CLIENT_ID = "active-client"
_ACTIVE_KEY = f"{_BASE_URL}|{_CLIENT_ID}"
_NAMED_CLIENT_ID = "named-client"
_NAMED_KEY = f"{_BASE_URL}|{_NAMED_CLIENT_ID}"
_SAND_AUTH_HOST = "auth.sand.paas.winning.wocio.de"


def _expired_bearer() -> CachedToken:
    now = time.time()
    return CachedToken(
        access_token="stale-access",
        refresh_token="stale-refresh",
        expires_at=now - 3600,
        client_secret="cli-secret",
    )


def _make_handler(
    recorded: list[httpx.Request],
) -> Callable[[httpx.Request], httpx.Response]:
    def _handler(request: httpx.Request) -> httpx.Response:
        recorded.append(request)
        if request.url.path.endswith("/openid-connect/token"):
            return httpx.Response(
                200,
                json={
                    "access_token": "fresh-access",
                    "refresh_token": "fresh-refresh",
                    "expires_in": 3600,
                    "token_type": "Bearer",
                },
            )
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(500, json={"unexpected": str(request.url)})

    return _handler


def _stub_network(recorded: list[httpx.Request]) -> None:
    """Replace only the httpx client; every layer above it runs for real."""
    mock_client = httpx.Client(
        base_url=_BASE_URL,
        transport=httpx.MockTransport(_make_handler(recorded)),
    )
    when(client_factory_mod)._build_cli_httpx_client(...).thenReturn(mock_client)


def _seed_prefs(cache_dir: Path, key: str, alias: str = "sand") -> None:
    CredentialPreferencesStore(cache_dir).save(
        key,
        CredentialPreferences(
            schema_version=1,
            environment="sand",
            auth_base_override=None,
            alias=alias,
        ),
    )


class TestBearerRefreshReachesCommand:
    def test_expired_bearer_order_command_refreshes_and_succeeds(
        self, runner: Any, tmp_path: Path
    ) -> None:
        FileTokenCache(tmp_path).save(_ACTIVE_KEY, _expired_bearer())
        ActiveCredentialStore(tmp_path).save(
            ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID)
        )
        _seed_prefs(tmp_path, _ACTIVE_KEY)
        recorded: list[httpx.Request] = []
        _stub_network(recorded)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "orders",
                "cancel",
                "ord-1",
                "--portfolio",
                "P1",
            ],
        )

        assert result.exit_code == 0
        deletes = [req for req in recorded if req.method == "DELETE"]
        assert len(deletes) == 1
        assert deletes[0].headers.get("Authorization") == "Bearer fresh-access"

    def test_refreshed_bearer_is_persisted_to_cache(
        self, runner: Any, tmp_path: Path
    ) -> None:
        FileTokenCache(tmp_path).save(_ACTIVE_KEY, _expired_bearer())
        ActiveCredentialStore(tmp_path).save(
            ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID)
        )
        _seed_prefs(tmp_path, _ACTIVE_KEY)
        _stub_network([])

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "orders",
                "cancel",
                "ord-1",
                "--portfolio",
                "P1",
            ],
        )

        assert result.exit_code == 0
        stored = FileTokenCache(tmp_path).load(_ACTIVE_KEY)
        assert stored is not None
        assert stored.access_token == "fresh-access"
        assert stored.client_secret == "cli-secret"


class TestAuthRefreshRealClientFactory:
    def test_named_alias_refresh_resolves_endpoints_from_prefs(
        self, runner: Any, tmp_path: Path
    ) -> None:
        FileTokenCache(tmp_path).save(_NAMED_KEY, _expired_bearer())
        _seed_prefs(tmp_path, _NAMED_KEY, alias="named")
        recorded: list[httpx.Request] = []
        _stub_network(recorded)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "auth",
                "refresh",
                "named",
            ],
        )

        assert result.exit_code == 0
        assert "Refreshed" in result.output
        token_posts = [
            req for req in recorded if req.url.path.endswith("/openid-connect/token")
        ]
        assert len(token_posts) == 1
        assert "sand" in str(token_posts[0].url)
        stored = FileTokenCache(tmp_path).load(_NAMED_KEY)
        assert stored is not None
        assert stored.access_token == "fresh-access"

    def test_named_alias_refresh_ignores_an_exported_environment(
        self, runner: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        FileTokenCache(tmp_path).save(_NAMED_KEY, _expired_bearer())
        _seed_prefs(tmp_path, _NAMED_KEY, alias="named")
        recorded: list[httpx.Request] = []
        _stub_network(recorded)
        monkeypatch.setenv("SMARTBROKER_ENV", "prod")

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "auth", "refresh", "named"]
        )

        assert result.exit_code == 0, result.output
        token_posts = [
            req for req in recorded if req.url.path.endswith("/openid-connect/token")
        ]
        assert [req.url.host for req in token_posts] == [_SAND_AUTH_HOST]

    def test_a_row_without_a_stored_issuer_is_not_refreshed_via_globals(
        self, runner: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        FileTokenCache(tmp_path).save(_ACTIVE_KEY, _expired_bearer())
        ActiveCredentialStore(tmp_path).save(
            ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID)
        )
        recorded: list[httpx.Request] = []
        _stub_network(recorded)
        monkeypatch.setenv("SMARTBROKER_ENV", "prod")

        result = runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "refresh"])

        assert result.exit_code == 2
        assert recorded == []
        assert "No authorization server is stored" in " ".join(result.output.split())


def _token_endpoint_down(
    recorded: list[httpx.Request],
) -> Callable[[httpx.Request], httpx.Response]:
    def _handler(request: httpx.Request) -> httpx.Response:
        recorded.append(request)
        if request.url.path.endswith("/openid-connect/token"):
            return httpx.Response(
                503,
                content=b"<html><body>Down for maintenance</body></html>",
                headers={"content-type": "text/html"},
            )
        return httpx.Response(500, json={"unexpected": str(request.url)})

    return _handler


class TestAuthRefreshTokenEndpointServerFault:
    def test_refresh_exits_with_the_server_error_code(
        self, runner: Any, tmp_path: Path
    ) -> None:
        FileTokenCache(tmp_path).save(_NAMED_KEY, _expired_bearer())
        _seed_prefs(tmp_path, _NAMED_KEY, alias="named")
        recorded: list[httpx.Request] = []
        mock_client = httpx.Client(
            base_url=_BASE_URL,
            transport=httpx.MockTransport(_token_endpoint_down(recorded)),
        )
        when(client_factory_mod)._build_cli_httpx_client(...).thenReturn(mock_client)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "refresh", "named"],
        )

        assert result.exit_code == 5
        token_posts = [
            req for req in recorded if req.url.path.endswith("/openid-connect/token")
        ]
        assert len(token_posts) == 1


class TestAuthRefreshSuppliedSecret:
    """A supplied secret reaches the active credential however it is named."""

    @pytest.mark.parametrize("argv", [(), ("active",)])
    def test_the_active_credential_refreshes_with_the_supplied_secret(
        self, runner: Any, tmp_path: Path, argv: tuple[str, ...]
    ) -> None:
        FileTokenCache(tmp_path).save(_ACTIVE_KEY, _expired_bearer())
        ActiveCredentialStore(tmp_path).save(
            ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID)
        )
        _seed_prefs(tmp_path, _ACTIVE_KEY, alias="active")
        recorded: list[httpx.Request] = []
        _stub_network(recorded)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--client-secret",
                "rotated-secret",
                "auth",
                "refresh",
                *argv,
            ],
        )

        assert result.exit_code == 0, result.output
        token_posts = [
            req for req in recorded if req.url.path.endswith("/openid-connect/token")
        ]
        assert len(token_posts) == 1
        assert b"client_secret=rotated-secret" in token_posts[0].content
