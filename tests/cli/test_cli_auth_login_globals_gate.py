"""Hard-break of global ``--base-url`` / ``--client-id`` on the auth
``refresh`` / ``logout`` / ``status`` subcommands.

Post-PRD #397 the auth-layer selector globals are valid input only on
``auth login``. The other three subcommands resolve their target via the
positional ``[<alias>]`` and reject the globals with a shared usage
error (exit 2). Data commands keep accepting the globals because they
feed ``make_client`` rather than credential resolution.
"""

import time
from pathlib import Path
from typing import Any

import smartbroker_plus_sdk._cli._positions_cmd as pos_cmd_mod
from mockito import when
from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferences,
    CredentialPreferencesStore,
)
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedToken
from smartbroker_plus_sdk._auth._token_cache._file_token_cache import FileTokenCache
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._credential_gate import reject_login_globals
from smartbroker_plus_sdk.trading import Positions

_PROD_URL = "https://api.prod.paas.winning.wocio.de"
_CLIENT = "test-client"

_SHARED_MSG = (
    "--base-url and --client-id are only accepted on 'auth login'. "
    "Pass the credential alias as a positional: "
    "'sbplus auth <subcommand> <alias>'."
)


def _fresh_token() -> CachedToken:
    return CachedToken(
        access_token="access",
        refresh_token="refresh",
        expires_at=time.time() + 3600,
    )


def _seed_prod(tmp_path: Path) -> str:
    key = f"{_PROD_URL}|{_CLIENT}"
    FileTokenCache(tmp_path).save(key, _fresh_token())
    CredentialPreferencesStore(tmp_path).save(
        key,
        CredentialPreferences(
            schema_version=1,
            environment="prod",
            auth_base_override=None,
            alias="prod",
        ),
    )
    return key


def _combined(result: Any) -> str:
    return " ".join((result.output + result.stderr).split())


class _FakePositionsResource:
    def get_positions_for_account(
        self,
        _portfolio_id: str,
        _account_id: str,
        **_kwargs: Any,
    ) -> Positions:
        return Positions.model_validate({"items": [], "size": 0, "total": 0})


class _FakeClient:
    def __init__(self) -> None:
        self.positions = _FakePositionsResource()


class TestRefreshRejectsLoginGlobals:
    """``auth refresh`` exits 2 when ``--base-url`` or ``--client-id`` is set."""

    def test_base_url_global_rejected(self, runner: Any, tmp_path: Path) -> None:
        _seed_prod(tmp_path)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                "https://x",
                "auth",
                "refresh",
            ],
        )

        assert result.exit_code == 2
        assert _SHARED_MSG in _combined(result)

    def test_client_id_global_with_positional_alias_still_rejected(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _seed_prod(tmp_path)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--client-id",
                "abc",
                "auth",
                "refresh",
                "prod",
            ],
        )

        assert result.exit_code == 2
        assert _SHARED_MSG in _combined(result)


class TestLogoutRejectsLoginGlobals:
    """``auth logout`` exits 2 when either selector global is set."""

    def test_both_globals_rejected(self, runner: Any, tmp_path: Path) -> None:
        _seed_prod(tmp_path)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                "https://x",
                "--client-id",
                "abc",
                "auth",
                "logout",
            ],
        )

        assert result.exit_code == 2
        assert _SHARED_MSG in _combined(result)


class TestStatusRejectsLoginGlobals:
    """``auth status`` exits 2 when ``--base-url`` is set."""

    def test_base_url_global_rejected(self, runner: Any, tmp_path: Path) -> None:
        _seed_prod(tmp_path)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                "https://x",
                "auth",
                "status",
            ],
        )

        assert result.exit_code == 2
        assert _SHARED_MSG in _combined(result)


class TestLoginStillAcceptsGlobals:
    """``auth login`` keeps the globals — the gate is not wired there."""

    def test_login_help_does_not_trip_the_gate(
        self, runner: Any, tmp_path: Path
    ) -> None:
        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                "https://x",
                "auth",
                "login",
                "--help",
            ],
        )

        assert result.exit_code == 0
        assert _SHARED_MSG not in _combined(result)


class TestDataCommandsUnaffected:
    """Data commands keep working with both the globals and ``--account``."""

    def test_positions_list_with_globals_and_account(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _seed_prod(tmp_path)
        when(pos_cmd_mod).make_client(...).thenReturn(_FakeClient())

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                _PROD_URL,
                "positions",
                "list",
                "--portfolio",
                "8904485001",
                "--account",
                "DE0099999999",
            ],
        )

        assert result.exit_code == 0
        assert _SHARED_MSG not in _combined(result)


class TestGateFunctionExists:
    """Structural — the shared gate is in ``_credential_gate``."""

    def test_reject_login_globals_is_importable(self) -> None:
        assert callable(reject_login_globals)
