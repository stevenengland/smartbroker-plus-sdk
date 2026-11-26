"""``sbplus auth logout`` ends the server session of every credential it removes."""

import time
from pathlib import Path
from typing import Any, cast

import pytest

import smartbroker_plus_sdk._cli._client_factory as client_factory_mod
from mockito import mock, verify, when
from smartbroker_plus_sdk import (
    ActiveCredential,
    ActiveCredentialStore,
    AuthenticationError,
    CachedToken,
    FileTokenCache,
    SmartbrokerClient,
)
from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferences,
    CredentialPreferencesStore,
)
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._credential import Credential
from smartbroker_plus_sdk._cli._environments import AuthEndpoints

_CLIENT_ID = "test-client"
_SAND_URL = "https://api.sand.paas.winning.wocio.de"
_PROD_URL = "https://api.smartbrokerplus.de"
_THREE_DAYS = 3 * 24 * 60 * 60


class _RevokeRecorder:
    """Stands in for ``make_client_no_auth`` and records what each revoke used."""

    def __init__(self, refuse: bool = False) -> None:
        self.refuse = refuse
        self.secrets: dict[str, str] = {}
        self.clients: dict[str, SmartbrokerClient] = {}

    def __call__(
        self,
        credential: Credential,
        endpoints: AuthEndpoints,
        client_secret: str,
        timeout: float,
    ) -> SmartbrokerClient:
        client = cast(SmartbrokerClient, mock(SmartbrokerClient))
        when(client).set_credentials(...).thenReturn(None)
        if self.refuse:
            when(client).logout().thenRaise(AuthenticationError("invalid_grant"))
        else:
            when(client).logout().thenReturn(None)
        self.secrets[credential.base_url] = client_secret
        self.clients[credential.base_url] = client
        return client


@pytest.fixture()
def recorder() -> _RevokeRecorder:
    revoke = _RevokeRecorder()
    when(client_factory_mod).make_client_no_auth(...).thenAnswer(revoke)
    return revoke


def _cache_credential(
    tmp_path: Path,
    base_url: str,
    alias: str,
    environment: str,
    refresh_expires_at: float | None = None,
) -> str:
    key = f"{base_url}|{_CLIENT_ID}"
    FileTokenCache(tmp_path).save(
        key,
        CachedToken(
            access_token=f"access-{alias}",
            refresh_token=f"refresh-{alias}",
            expires_at=time.time() + 3600,
            refresh_expires_at=refresh_expires_at,
            client_secret=f"secret-{alias}",
        ),
    )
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
    return runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "logout", *args])


def _assert_revoked(recorder: _RevokeRecorder, base_url: str, alias: str) -> None:
    client = recorder.clients[base_url]
    verify(client).set_credentials(
        access_token=f"access-{alias}",
        refresh_token=f"refresh-{alias}",
        expires_in=0,
    )
    verify(client).logout()
    assert recorder.secrets[base_url] == f"secret-{alias}"


class TestRevokesEveryRemovedCredential:
    def test_the_active_credential_is_revoked_with_its_own_secret(
        self, runner: Any, tmp_path: Path, recorder: _RevokeRecorder
    ) -> None:
        key = _cache_credential(tmp_path, _PROD_URL, "prod", "prod")
        _set_active(tmp_path, _PROD_URL)

        result = _logout(runner, tmp_path)

        assert result.exit_code == 0, result.output
        _assert_revoked(recorder, _PROD_URL, "prod")
        assert FileTokenCache(tmp_path).load(key) is None

    def test_a_named_alias_is_revoked(
        self, runner: Any, tmp_path: Path, recorder: _RevokeRecorder
    ) -> None:
        _cache_credential(tmp_path, _SAND_URL, "sand", "sand")
        key = _cache_credential(tmp_path, _PROD_URL, "prod", "prod")
        _set_active(tmp_path, _SAND_URL)

        result = _logout(runner, tmp_path, "prod")

        assert result.exit_code == 0, result.output
        _assert_revoked(recorder, _PROD_URL, "prod")
        assert _SAND_URL not in recorder.clients
        assert FileTokenCache(tmp_path).load(key) is None

    def test_all_revokes_every_cached_credential(
        self, runner: Any, tmp_path: Path, recorder: _RevokeRecorder
    ) -> None:
        _cache_credential(tmp_path, _SAND_URL, "sand", "sand")
        _cache_credential(tmp_path, _PROD_URL, "prod", "prod")
        _set_active(tmp_path, _SAND_URL)

        result = _logout(runner, tmp_path, "--all")

        assert result.exit_code == 0, result.output
        _assert_revoked(recorder, _SAND_URL, "sand")
        _assert_revoked(recorder, _PROD_URL, "prod")
        assert FileTokenCache(tmp_path).keys() == []


class TestRefusedRevoke:
    @pytest.mark.parametrize("args", [(), ("prod",), ("--all",)])
    def test_a_refusal_warns_on_stderr_and_still_removes_locally(
        self,
        runner: Any,
        tmp_path: Path,
        recorder: _RevokeRecorder,
        args: tuple[str, ...],
    ) -> None:
        recorder.refuse = True
        key = _cache_credential(tmp_path, _PROD_URL, "prod", "prod")
        _set_active(tmp_path, _PROD_URL)

        result = _logout(runner, tmp_path, *args)

        assert result.exit_code == 0, result.output
        assert "could not end the server session" in result.stderr
        assert "prod" in result.stderr
        assert "could not end" not in result.stdout
        assert FileTokenCache(tmp_path).load(key) is None

    def test_an_accepted_revoke_prints_no_warning(
        self, runner: Any, tmp_path: Path, recorder: _RevokeRecorder
    ) -> None:
        _cache_credential(tmp_path, _PROD_URL, "prod", "prod")
        _set_active(tmp_path, _PROD_URL)

        result = _logout(runner, tmp_path)

        assert "could not end the server session" not in result.output


class TestNoNearEndNotice:
    def test_logging_out_near_the_session_end_prints_no_reminder_to_log_out(
        self, runner: Any, tmp_path: Path, recorder: _RevokeRecorder
    ) -> None:
        _cache_credential(
            tmp_path,
            _PROD_URL,
            "prod",
            "prod",
            refresh_expires_at=time.time() + _THREE_DAYS,
        )
        _set_active(tmp_path, _PROD_URL)

        result = _logout(runner, tmp_path)

        assert result.exit_code == 0, result.output
        assert "Your session ends on" not in result.output
