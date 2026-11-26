"""Each credential ``auth logout`` removes is revoked at its own authorization server.

Only the httpx client is replaced; the client factory, the OAuth client and the
logout form run for real, so these tests observe where the request goes and
what it carries rather than which helper was called.
"""

import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs

import httpx
import pytest

import smartbroker_plus_sdk._cli._client_factory as client_factory_mod
from mockito import when
from smartbroker_plus_sdk import (
    ActiveCredential,
    ActiveCredentialStore,
    CachedToken,
    FileTokenCache,
)
from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferences,
    CredentialPreferencesStore,
)
from smartbroker_plus_sdk._cli._app import app

_CLIENT_ID = "test-client"
_SAND_URL = "https://api.sand.paas.winning.wocio.de"
_PROD_URL = "https://api.smartbrokerplus.de"
_SAND_LOGOUT = (
    "https://auth.sand.paas.winning.wocio.de/realms/smartbroker"
    "/protocol/openid-connect/logout"
)
_PROD_LOGOUT = (
    "https://secure.smartbrokerplus.de/realms/smartbroker"
    "/protocol/openid-connect/logout"
)
_FOREIGN_AUTH_BASE = "https://idp.example.test/realms/other"
_SUPPLIED_SECRET = "supplied-secret"  # pragma: allowlist secret
_NOT_REVOKED = "could not end the server session"


_EXPORTED = (
    "SMARTBROKER_ENV",
    "SMARTBROKER_AUTH_BASE_URL",
    "SMARTBROKER_CLIENT_SECRET",
)


@pytest.fixture()
def exported(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Clear the selectors a developer's shell may export, then set the given ones."""
    for name in _EXPORTED:
        monkeypatch.delenv(name, raising=False)

    def _export(**env: str) -> None:
        for name, value in env.items():
            monkeypatch.setenv(name, value)

    return _export


def _handler(
    recorded: list[httpx.Request],
) -> Callable[[httpx.Request], httpx.Response]:
    def _answer(request: httpx.Request) -> httpx.Response:
        recorded.append(request)
        return httpx.Response(204)

    return _answer


@pytest.fixture()
def requests_sent() -> list[httpx.Request]:
    recorded: list[httpx.Request] = []
    when(client_factory_mod)._build_cli_httpx_client(...).thenAnswer(
        lambda base_url, timeout: httpx.Client(
            base_url=base_url,
            transport=httpx.MockTransport(_handler(recorded)),
        )
    )
    return recorded


def _cache_credential(
    tmp_path: Path,
    base_url: str,
    alias: str,
    environment: str | None,
    secret: str | None = None,
) -> str:
    key = f"{base_url}|{_CLIENT_ID}"
    FileTokenCache(tmp_path).save(
        key,
        CachedToken(
            access_token=f"access-{alias}",
            refresh_token=f"refresh-{alias}",
            expires_at=time.time() + 3600,
            client_secret=secret,
        ),
    )
    if environment is not None:
        CredentialPreferencesStore(tmp_path).save(
            key,
            CredentialPreferences(
                schema_version=1,
                environment=environment,
                auth_base_override=None,
                alias=alias,
            ),
        )
    return key


def _set_active(tmp_path: Path, base_url: str) -> None:
    ActiveCredentialStore(tmp_path).save(
        ActiveCredential(base_url=base_url, client_id=_CLIENT_ID)
    )


def _logout(runner: Any, tmp_path: Path, *args: str) -> Any:
    return runner.invoke(app, ["--cache-dir", str(tmp_path), *args])


_Form = dict[str, list[str]]


def _sent(requests: list[httpx.Request]) -> dict[str, _Form]:
    return {str(req.url): parse_qs(req.content.decode("utf-8")) for req in requests}


def _assert_form(form: dict[str, list[str]], alias: str) -> None:
    assert form["client_id"] == [_CLIENT_ID]
    assert form["client_secret"] == [f"secret-{alias}"]
    assert form["refresh_token"] == [f"refresh-{alias}"]


class TestOwnAuthorizationServer:
    def test_a_named_alias_ignores_the_exported_environment(
        self,
        runner: Any,
        tmp_path: Path,
        requests_sent: list[httpx.Request],
        exported: Callable[..., None],
    ) -> None:
        _cache_credential(tmp_path, _SAND_URL, "sand", "sand", "secret-sand")
        _cache_credential(tmp_path, _PROD_URL, "prod", "prod", "secret-prod")
        _set_active(tmp_path, _SAND_URL)

        exported(SMARTBROKER_ENV="sand")

        result = _logout(runner, tmp_path, "auth", "logout", "prod")

        assert result.exit_code == 0, result.output
        sent = _sent(requests_sent)
        assert list(sent) == [_PROD_LOGOUT]
        _assert_form(sent[_PROD_LOGOUT], "prod")

    def test_all_ignores_a_global_auth_base_url(
        self,
        runner: Any,
        tmp_path: Path,
        requests_sent: list[httpx.Request],
        exported: Callable[..., None],
    ) -> None:
        _cache_credential(tmp_path, _SAND_URL, "sand", "sand", "secret-sand")
        _cache_credential(tmp_path, _PROD_URL, "prod", "prod", "secret-prod")
        _set_active(tmp_path, _SAND_URL)

        result = _logout(
            runner,
            tmp_path,
            "--auth-base-url",
            _FOREIGN_AUTH_BASE,
            "auth",
            "logout",
            "--all",
        )

        assert result.exit_code == 0, result.output
        sent = _sent(requests_sent)
        assert sorted(sent) == sorted([_SAND_LOGOUT, _PROD_LOGOUT])
        _assert_form(sent[_SAND_LOGOUT], "sand")
        _assert_form(sent[_PROD_LOGOUT], "prod")

    def test_the_active_credential_ignores_a_global_env(
        self,
        runner: Any,
        tmp_path: Path,
        requests_sent: list[httpx.Request],
        exported: Callable[..., None],
    ) -> None:
        _cache_credential(tmp_path, _PROD_URL, "prod", "prod", "secret-prod")
        _set_active(tmp_path, _PROD_URL)

        result = _logout(runner, tmp_path, "--env", "sand", "auth", "logout")

        assert result.exit_code == 0, result.output
        sent = _sent(requests_sent)
        assert list(sent) == [_PROD_LOGOUT]
        _assert_form(sent[_PROD_LOGOUT], "prod")


class TestNothingToRevokeWith:
    def test_a_non_active_credential_without_a_cached_secret_is_not_revoked(
        self,
        runner: Any,
        tmp_path: Path,
        requests_sent: list[httpx.Request],
        exported: Callable[..., None],
    ) -> None:
        _cache_credential(tmp_path, _SAND_URL, "sand", "sand", "secret-sand")
        key = _cache_credential(tmp_path, _PROD_URL, "prod", "prod", secret=None)
        _set_active(tmp_path, _SAND_URL)

        exported(SMARTBROKER_CLIENT_SECRET=_SUPPLIED_SECRET)

        result = _logout(runner, tmp_path, "auth", "logout", "prod")

        assert result.exit_code == 0, result.output
        assert requests_sent == []
        assert _NOT_REVOKED in result.stderr
        assert _SUPPLIED_SECRET not in result.output
        assert "refresh-prod" not in result.output
        assert FileTokenCache(tmp_path).load(key) is None

    def test_a_non_active_credential_without_stored_endpoints_is_not_revoked(
        self,
        runner: Any,
        tmp_path: Path,
        requests_sent: list[httpx.Request],
        exported: Callable[..., None],
    ) -> None:
        _cache_credential(tmp_path, _SAND_URL, "sand", "sand", "secret-sand")
        _cache_credential(tmp_path, _PROD_URL, "prod", None, "secret-prod")
        _set_active(tmp_path, _SAND_URL)

        exported(SMARTBROKER_ENV="prod")

        result = _logout(runner, tmp_path, "auth", "logout", "--all")

        assert result.exit_code == 0, result.output
        assert list(_sent(requests_sent)) == [_SAND_LOGOUT]
        assert _NOT_REVOKED in result.stderr
        assert "secret-prod" not in result.output
        assert "refresh-prod" not in result.output
        assert FileTokenCache(tmp_path).keys() == []

    def test_the_active_credential_falls_back_to_the_supplied_secret(
        self,
        runner: Any,
        tmp_path: Path,
        requests_sent: list[httpx.Request],
        exported: Callable[..., None],
    ) -> None:
        _cache_credential(tmp_path, _PROD_URL, "prod", "prod", secret=None)
        _set_active(tmp_path, _PROD_URL)

        exported(SMARTBROKER_CLIENT_SECRET=_SUPPLIED_SECRET)

        result = _logout(runner, tmp_path, "auth", "logout")

        assert result.exit_code == 0, result.output
        sent = _sent(requests_sent)
        assert list(sent) == [_PROD_LOGOUT]
        assert sent[_PROD_LOGOUT]["client_secret"] == [_SUPPLIED_SECRET]

    def test_the_active_credential_without_stored_endpoints_is_not_revoked(
        self,
        runner: Any,
        tmp_path: Path,
        requests_sent: list[httpx.Request],
        exported: Callable[..., None],
    ) -> None:
        key = _cache_credential(tmp_path, _SAND_URL, "sand", None, "secret-sand")
        _set_active(tmp_path, _SAND_URL)

        exported(SMARTBROKER_AUTH_BASE_URL=_FOREIGN_AUTH_BASE)

        result = _logout(runner, tmp_path, "auth", "logout")

        assert result.exit_code == 0, result.output
        assert requests_sent == []
        assert _NOT_REVOKED in result.stderr
        assert "secret-sand" not in result.output
        assert "refresh-sand" not in result.output
        assert FileTokenCache(tmp_path).load(key) is None


class TestReplacementSecret:
    def test_the_active_credential_uses_a_supplied_replacement_secret(
        self,
        runner: Any,
        tmp_path: Path,
        requests_sent: list[httpx.Request],
        exported: Callable[..., None],
    ) -> None:
        _cache_credential(tmp_path, _PROD_URL, "prod", "prod", "secret-prod")
        _set_active(tmp_path, _PROD_URL)

        exported(SMARTBROKER_CLIENT_SECRET=_SUPPLIED_SECRET)

        result = _logout(runner, tmp_path, "auth", "logout")

        assert result.exit_code == 0, result.output
        sent = _sent(requests_sent)
        assert list(sent) == [_PROD_LOGOUT]
        assert sent[_PROD_LOGOUT]["client_secret"] == [_SUPPLIED_SECRET]

    def test_all_gives_the_replacement_to_the_active_credential_only(
        self,
        runner: Any,
        tmp_path: Path,
        requests_sent: list[httpx.Request],
        exported: Callable[..., None],
    ) -> None:
        _cache_credential(tmp_path, _SAND_URL, "sand", "sand", "secret-sand")
        _cache_credential(tmp_path, _PROD_URL, "prod", "prod", "secret-prod")
        _set_active(tmp_path, _PROD_URL)

        exported(SMARTBROKER_CLIENT_SECRET=_SUPPLIED_SECRET)

        result = _logout(runner, tmp_path, "auth", "logout", "--all")

        assert result.exit_code == 0, result.output
        sent = _sent(requests_sent)
        assert sent[_PROD_LOGOUT]["client_secret"] == [_SUPPLIED_SECRET]
        _assert_form(sent[_SAND_LOGOUT], "sand")


class TestSameAnswerOnEveryPath:
    """A row is revoked or refused the same way whichever logout reaches it."""

    @pytest.mark.parametrize("argv", [(), ("--all",)])
    def test_a_prefs_less_active_row_is_refused_alike(
        self,
        runner: Any,
        tmp_path: Path,
        requests_sent: list[httpx.Request],
        exported: Callable[..., None],
        argv: tuple[str, ...],
    ) -> None:
        key = _cache_credential(tmp_path, _SAND_URL, "sand", None, "secret-sand")
        _set_active(tmp_path, _SAND_URL)

        result = _logout(runner, tmp_path, "auth", "logout", *argv)

        assert result.exit_code == 0, result.output
        assert requests_sent == []
        assert _NOT_REVOKED in result.stderr
        assert "No authorization server is stored" in " ".join(result.stderr.split())
        assert FileTokenCache(tmp_path).load(key) is None
