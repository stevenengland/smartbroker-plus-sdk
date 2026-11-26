"""Unit tests for the CLI's shared bearer refresh."""

import logging
import time
from typing import Any, Optional, cast

import pytest
from mockito import mock, verify, when

import smartbroker_plus_sdk._cli._client_factory as client_factory_mod
from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk._auth._credential_prefs import CredentialPreferences
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import CredentialEntry, entry_for
from smartbroker_plus_sdk._cli._exceptions import CliConfigurationError
from smartbroker_plus_sdk._cli._refresh_bearer import refresh_bearer
from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk import TokenResponse
from smartbroker_plus_sdk.exceptions import SessionInvalidCause, SessionInvalidError

_KEY = "https://api.example.com|client-1"
_SAND_TOKEN_HOST = "auth.sand.paas.winning.wocio.de"
_SAND_PREFS = CredentialPreferences(
    schema_version=1, environment="sand", auth_base_override=None, alias="sand"
)


def _entry(
    *, active: bool = True, prefs: Optional[CredentialPreferences] = _SAND_PREFS
) -> CredentialEntry:
    return entry_for(_KEY, prefs, active_key=_KEY if active else None)


def _expired_cached(secret: Optional[str] = "cli-secret") -> CachedToken:
    return CachedToken(
        access_token="old-access",
        refresh_token="old-refresh",
        expires_at=time.time() - 3600,
        client_secret=secret,
    )


def _token_response() -> TokenResponse:
    return TokenResponse(
        access_token="new-access",
        refresh_token="new-refresh",
        expires_in=3600,
        token_type="Bearer",
    )


class _BuiltClients:
    """Stands in for the factory's client constructor and records each build."""

    def __init__(self, client: Any) -> None:
        self.client = client
        self.secrets: list[str] = []
        self.token_hosts: list[str] = []

    def __call__(
        self, _credential: Any, endpoints: Any, client_secret: str, _timeout: float
    ) -> SmartbrokerClient:
        self.secrets.append(client_secret)
        self.token_hosts.append(endpoints.token_url.split("/")[2])
        return cast(SmartbrokerClient, self.client)


def _stub_client(result: Any = None) -> _BuiltClients:
    client = mock(SmartbrokerClient)
    when(client).set_credentials(...).thenReturn(None)
    if isinstance(result, Exception):
        when(client).refresh_access_token().thenRaise(result)
    else:
        when(client).refresh_access_token().thenReturn(_token_response())
    built = _BuiltClients(client)
    when(client_factory_mod).make_client_no_auth(...).thenAnswer(built)
    return built


def _cache() -> Any:
    cache = mock()
    when(cache).save(...).thenReturn(None)
    return cache


class TestRefreshBearer:
    def test_keeps_the_client_secret_and_replaces_the_bearer(self) -> None:
        _stub_client()

        refreshed = refresh_bearer(CliContext(), _entry(), _expired_cached(), _cache())

        assert refreshed.client_secret == "cli-secret"
        assert refreshed.access_token == "new-access"

    def test_persists_under_the_entrys_cache_key(self) -> None:
        _stub_client()
        cache = _cache()

        refreshed = refresh_bearer(CliContext(), _entry(), _expired_cached(), cache)

        verify(cache).save(_KEY, refreshed)

    def test_raises_on_refresh_token_rejection(self) -> None:
        _stub_client(
            SessionInvalidError("invalid_grant", cause=SessionInvalidCause.UNKNOWN)
        )

        with pytest.raises(SessionInvalidError):
            refresh_bearer(CliContext(), _entry(), _expired_cached(), mock())

    def test_goes_to_the_stored_issuer_whatever_the_context_selects(self) -> None:
        built = _stub_client()

        refresh_bearer(
            CliContext(environment="prod"), _entry(), _expired_cached(), _cache()
        )

        assert built.token_hosts == [_SAND_TOKEN_HOST]

    def test_refuses_a_row_without_a_stored_issuer(self) -> None:
        built = _stub_client()

        with pytest.raises(CliConfigurationError, match="No authorization server"):
            refresh_bearer(
                CliContext(environment="sand"),
                _entry(prefs=None),
                _expired_cached(),
                _cache(),
            )

        assert built.secrets == []


class TestClientSecretPrecedence:
    def test_a_supplied_secret_replaces_the_cached_one_for_the_active_row(
        self,
    ) -> None:
        built = _stub_client()

        refresh_bearer(
            CliContext(client_secret="ctx-secret"),
            _entry(active=True),
            _expired_cached(),
            _cache(),
        )

        assert built.secrets == ["ctx-secret"]

    def test_a_supplied_secret_never_reaches_another_row(self) -> None:
        built = _stub_client()

        refresh_bearer(
            CliContext(client_secret="ctx-secret"),
            _entry(active=False),
            _expired_cached(),
            _cache(),
        )

        assert built.secrets == ["cli-secret"]

    def test_the_cached_secret_is_used_when_none_is_supplied(self) -> None:
        built = _stub_client()

        refresh_bearer(CliContext(), _entry(), _expired_cached(), _cache())

        assert built.secrets == ["cli-secret"]

    def test_refuses_when_no_secret_is_known(self) -> None:
        _stub_client()

        with pytest.raises(CliConfigurationError, match="No client secret"):
            refresh_bearer(
                CliContext(), _entry(active=False), _expired_cached(None), _cache()
            )


def test_emits_debug_log_on_success(caplog: pytest.LogCaptureFixture) -> None:
    _stub_client()

    with caplog.at_level(
        logging.DEBUG, logger="smartbroker_plus_sdk._cli._refresh_bearer"
    ):
        refresh_bearer(CliContext(), _entry(), _expired_cached(), _cache())

    assert any("refreshed bearer" in record.message for record in caplog.records)
