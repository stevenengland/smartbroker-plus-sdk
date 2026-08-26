"""Behavioral tests for ``sbplus auth 2fa`` subcommands."""

import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

import pytest
from mockito import mock, verify, when

import smartbroker_plus_sdk._auth._two_factor_poll as two_fa_poll_mod
import smartbroker_plus_sdk._cli._auth_two_factor_cmd as two_fa_cmd_mod
from smartbroker_plus_sdk import ActiveCredential
from smartbroker_plus_sdk import ActiveCredentialStore
from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedTwoFactorToken
from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk import (
    ApprovalRequiredError,
    AuthenticationError,
    NotFoundError,
    TwoFactorCause,
    TwoFactorError,
    TwoFactorTokenExpiredError,
)
from smartbroker_plus_sdk import Token, TokenStatus

_BASE_URL = "http://api.example.com"
_CLIENT_ID = "test-client"
_ACCOUNT_KEY = f"{_BASE_URL}|{_CLIENT_ID}"

_TOKEN_ID = "64aedd1b-0fbb-4304-83cb-f4bbb43e5d4d"

# The undecorated ``create`` callback. ``cli_error_handler`` absorbs every
# exception into a ``typer.Exit``, so the raised error is only observable
# below the decorator, which ``functools.wraps`` exposes as ``__wrapped__``.
_decorated_create: Any = two_fa_cmd_mod.create
_create_callback: Callable[..., None] = _decorated_create.__wrapped__


def _fresh_bearer() -> CachedToken:
    return CachedToken(
        access_token="bearer",
        refresh_token="refresh",
        expires_at=time.time() + 3600,
    )


def _setup_cache(cache_dir: Path) -> None:
    cache = FileTokenCache(cache_dir)
    cache.save(_ACCOUNT_KEY, _fresh_bearer())
    store = ActiveCredentialStore(cache_dir)
    store.save(ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID))


def _pending_token() -> Token:
    return Token(
        id=_TOKEN_ID,
        status=TokenStatus.PENDING,
        iat=1_727_798_768,
        exp=1_727_800_568,
    )


def _pending_token_future() -> Token:
    """``--wait`` polling drives ``poll_flow``, which checks ``token.exp``;
    use a future ``exp`` so the test exercises the approval path rather
    than the wall-clock-expiry guard.
    """
    now = int(time.time())
    return Token(
        id=_TOKEN_ID,
        status=TokenStatus.PENDING,
        iat=now,
        exp=now + 1800,
    )


def _stub_make_client_returning(stub_two_factor: Any) -> Any:
    fake_client: Any = mock(SmartbrokerClient)
    fake_client.two_factor = stub_two_factor
    when(fake_client).get_valid_access_token().thenReturn("bearer")
    when(two_fa_cmd_mod).make_client(...).thenReturn(fake_client)
    return fake_client


class TestHelp:
    def test_2fa_help_lists_create(self, runner: Any) -> None:
        result = runner.invoke(app, ["auth", "2fa", "--help"])
        assert result.exit_code == 0
        assert "create" in result.output

    def test_2fa_create_help(self, runner: Any) -> None:
        result = runner.invoke(app, ["auth", "2fa", "create", "--help"])
        assert result.exit_code == 0


class TestCreateHappyPath:
    def test_prints_token_id_and_status_and_exits_zero(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache(tmp_path)
        stub_two_factor = mock()
        when(stub_two_factor).create_token("bearer").thenReturn(_pending_token())
        _stub_make_client_returning(stub_two_factor)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", "create"],
        )

        assert result.exit_code == 0
        assert _TOKEN_ID in result.output
        assert "PENDING" in result.output

    def test_persists_cached_two_factor_token_nested_on_cached_token(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache(tmp_path)
        stub_two_factor = mock()
        when(stub_two_factor).create_token("bearer").thenReturn(_pending_token())
        _stub_make_client_returning(stub_two_factor)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", "create"],
        )

        assert result.exit_code == 0
        cache = FileTokenCache(tmp_path)
        cached = cache.load(_ACCOUNT_KEY)
        assert cached is not None
        assert cached.two_factor is not None
        assert cached.two_factor.id == _TOKEN_ID
        assert cached.two_factor.status == "PENDING"
        assert cached.two_factor.iat == 1_727_798_768
        assert cached.two_factor.exp == 1_727_800_568


class TestCreateWaitFlag:
    def test_wait_blocks_until_approved_and_exits_zero(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache(tmp_path)
        stub_two_factor = mock()
        when(stub_two_factor).create_token("bearer").thenReturn(_pending_token_future())
        when(stub_two_factor).get_token_status(_TOKEN_ID, "bearer").thenReturn(
            TokenStatus.PENDING
        ).thenReturn(TokenStatus.PENDING).thenReturn(TokenStatus.APPROVED)
        _stub_make_client_returning(stub_two_factor)
        when(two_fa_cmd_mod.time).sleep(...).thenReturn(None)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", "create", "--wait"],
        )

        assert result.exit_code == 0
        assert "APPROVED" in result.output
        cache = FileTokenCache(tmp_path)
        cached = cache.load(_ACCOUNT_KEY)
        assert cached is not None
        assert cached.two_factor is not None
        assert cached.two_factor.status == "APPROVED"

    def test_wait_timeout_exits_nonzero(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache(tmp_path)
        stub_two_factor = mock()
        when(stub_two_factor).create_token("bearer").thenReturn(_pending_token_future())
        when(stub_two_factor).get_token_status(_TOKEN_ID, "bearer").thenReturn(
            TokenStatus.PENDING
        )
        _stub_make_client_returning(stub_two_factor)

        clock = [1000.0]

        def fake_monotonic() -> float:
            return clock[0]

        def fake_sleep(seconds: float) -> None:
            clock[0] += seconds

        when(two_fa_poll_mod.time).monotonic().thenAnswer(fake_monotonic)
        when(two_fa_cmd_mod.time).sleep(...).thenAnswer(fake_sleep)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "auth",
                "2fa",
                "create",
                "--wait",
                "5",
            ],
        )

        assert result.exit_code != 0

    def test_wait_alone_uses_default_timeout_300(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache(tmp_path)
        stub_two_factor = mock()
        when(stub_two_factor).create_token("bearer").thenReturn(_pending_token())
        _stub_make_client_returning(stub_two_factor)

        captured: dict[str, float] = {}

        def fake_poll(
            client: Any,
            token_id: str,
            bearer: str,
            timeout: float,
        ) -> TokenStatus:
            captured["timeout"] = timeout
            return TokenStatus.APPROVED

        when(two_fa_cmd_mod)._poll_for_approval(...).thenAnswer(fake_poll)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", "create", "--wait"],
        )

        assert result.exit_code == 0
        assert int(captured["timeout"]) == 300

    def test_wait_with_value_uses_n(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache(tmp_path)
        stub_two_factor = mock()
        when(stub_two_factor).create_token("bearer").thenReturn(_pending_token())
        _stub_make_client_returning(stub_two_factor)

        captured: dict[str, float] = {}

        def fake_poll(
            client: Any,
            token_id: str,
            bearer: str,
            timeout: float,
        ) -> TokenStatus:
            captured["timeout"] = timeout
            return TokenStatus.APPROVED

        when(two_fa_cmd_mod)._poll_for_approval(...).thenAnswer(fake_poll)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "auth",
                "2fa",
                "create",
                "--wait",
                "120",
            ],
        )

        assert result.exit_code == 0
        assert int(captured["timeout"]) == 120


class TestCreateApprovalRequired:
    """A device-bound token the account holder has not yet approved."""

    def test_raises_with_the_device_approval_cause(self, tmp_path: Path) -> None:
        _setup_cache(tmp_path)
        stub_two_factor = mock()
        when(stub_two_factor).create_token("bearer").thenReturn(
            ApprovalRequiredError(token=_pending_token())
        )
        _stub_make_client_returning(stub_two_factor)
        ctx = SimpleNamespace(obj=CliContext(cache_dir=str(tmp_path)))

        with pytest.raises(TwoFactorError) as excinfo:
            _create_callback(ctx=ctx, wait=None)

        assert excinfo.value.cause is TwoFactorCause.DEVICE_APPROVAL_REQUIRED


class TestCreateNoBearer:
    def test_no_cached_credentials_exits_nonzero_with_login_pointer(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        # No _setup_cache call → no cached token, no active account
        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                _BASE_URL,
                "--client-id",
                _CLIENT_ID,
                "auth",
                "2fa",
                "create",
            ],
        )

        assert result.exit_code != 0
        assert "sbplus auth login" in result.output


_TWO_FACTOR_IAT = 1_727_798_768
_TWO_FACTOR_EXP = 1_727_800_568
_FIXED_NOW = float(_TWO_FACTOR_EXP - 300)


def _cached_two_factor() -> CachedTwoFactorToken:
    return CachedTwoFactorToken(
        id=_TOKEN_ID,
        status="APPROVED",
        iat=_TWO_FACTOR_IAT,
        exp=_TWO_FACTOR_EXP,
    )


def _setup_cache_with_two_factor(cache_dir: Path) -> None:
    cache = FileTokenCache(cache_dir)
    bearer = CachedToken(
        access_token="bearer",
        refresh_token="refresh",
        expires_at=time.time() + 3600,
        two_factor=_cached_two_factor(),
    )
    cache.save(_ACCOUNT_KEY, bearer)
    store = ActiveCredentialStore(cache_dir)
    store.save(ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID))


def _stub_make_client_with_transactions(
    stub_two_factor: Any, pending_count: int
) -> Any:
    from mockito import mock as mkk

    fake_transactions = mkk()
    fake_txns = [mkk() for _ in range(pending_count)]
    when(fake_transactions).list_pending().thenReturn(fake_txns)

    fake_client: Any = mkk(SmartbrokerClient)
    fake_client.two_factor = stub_two_factor
    when(fake_client).get_valid_access_token().thenReturn("bearer")
    fake_client.transactions = fake_transactions
    when(two_fa_cmd_mod).make_client(...).thenReturn(fake_client)
    return fake_client


class TestTwoFactorStatus:
    def test_status_shows_2fa_fields_and_bearer_exits_zero(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache_with_two_factor(tmp_path)
        stub_two_factor = mock()
        _stub_make_client_with_transactions(stub_two_factor, 0)
        when(two_fa_cmd_mod.time).time().thenReturn(_FIXED_NOW)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", "status"],
        )

        assert result.exit_code == 0
        assert _TOKEN_ID in result.output
        assert "APPROVED" in result.output
        assert str(_TWO_FACTOR_IAT) in result.output
        assert str(_TWO_FACTOR_EXP) in result.output
        assert "300" in result.output  # time-to-expiry seconds

    def test_status_appends_pending_tx_hint_when_n_gt_0(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache_with_two_factor(tmp_path)
        stub_two_factor = mock()
        _stub_make_client_with_transactions(stub_two_factor, 2)
        when(two_fa_cmd_mod.time).time().thenReturn(_FIXED_NOW)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", "status"],
        )

        assert result.exit_code == 0
        assert "2" in result.output
        assert "transactions list-pending" in result.output

    def test_status_no_pending_tx_hint_when_zero(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache_with_two_factor(tmp_path)
        stub_two_factor = mock()
        _stub_make_client_with_transactions(stub_two_factor, 0)
        when(two_fa_cmd_mod.time).time().thenReturn(_FIXED_NOW)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", "status"],
        )

        assert result.exit_code == 0
        assert "transactions list-pending" not in result.output

    def test_status_shows_no_2fa_indication_when_no_cached_2fa(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache(tmp_path)  # bearer only, no two_factor
        stub_two_factor = mock()
        _stub_make_client_with_transactions(stub_two_factor, 0)
        when(two_fa_cmd_mod.time).time().thenReturn(_FIXED_NOW)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", "status"],
        )

        assert result.exit_code == 0
        assert (
            "no 2FA token" in result.output.lower()
            or "no 2fa token" in result.output.lower()
        )


def _pending_cached_two_factor() -> CachedTwoFactorToken:
    return CachedTwoFactorToken(
        id=_TOKEN_ID,
        status="PENDING",
        iat=_TWO_FACTOR_IAT,
        exp=_TWO_FACTOR_EXP,
    )


def _setup_cache_with_pending_two_factor(cache_dir: Path) -> None:
    cache = FileTokenCache(cache_dir)
    bearer = CachedToken(
        access_token="bearer",
        refresh_token="refresh",
        expires_at=time.time() + 3600,
        two_factor=_pending_cached_two_factor(),
    )
    cache.save(_ACCOUNT_KEY, bearer)
    store = ActiveCredentialStore(cache_dir)
    store.save(ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID))


def _setup_cache_with_pending_two_factor_expired_bearer(cache_dir: Path) -> None:
    cache = FileTokenCache(cache_dir)
    bearer = CachedToken(
        access_token="bearer",
        refresh_token="refresh",
        expires_at=time.time() - 100,
        two_factor=_pending_cached_two_factor(),
    )
    cache.save(_ACCOUNT_KEY, bearer)
    store = ActiveCredentialStore(cache_dir)
    store.save(ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID))


class TestTwoFactorStatusSelfHealing:
    def test_approved_does_not_call_get_token_status(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache_with_two_factor(tmp_path)
        stub_two_factor = mock()
        _stub_make_client_with_transactions(stub_two_factor, 0)
        when(two_fa_cmd_mod.time).time().thenReturn(_FIXED_NOW)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", "status"],
        )

        assert result.exit_code == 0
        assert "APPROVED" in result.output
        verify(stub_two_factor, times=0).get_token_status(...)

    def test_pending_calls_get_token_status_and_shows_refreshed_status(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache_with_pending_two_factor(tmp_path)
        stub_two_factor = mock()
        when(stub_two_factor).get_token_status(_TOKEN_ID, "bearer").thenReturn(
            TokenStatus.APPROVED
        )
        _stub_make_client_with_transactions(stub_two_factor, 0)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", "status"],
        )

        assert result.exit_code == 0
        assert "APPROVED" in result.output
        verify(stub_two_factor).get_token_status(_TOKEN_ID, "bearer")
        cache = FileTokenCache(tmp_path)
        cached = cache.load(_ACCOUNT_KEY)
        assert cached is not None
        assert cached.two_factor is not None
        assert cached.two_factor.status == "APPROVED"

    def test_verbose_shows_refreshed_footer_after_pending_refresh(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache_with_pending_two_factor(tmp_path)
        stub_two_factor = mock()
        when(stub_two_factor).get_token_status(_TOKEN_ID, "bearer").thenReturn(
            TokenStatus.APPROVED
        )
        _stub_make_client_with_transactions(stub_two_factor, 0)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "-v", "auth", "2fa", "status"],
        )

        assert result.exit_code == 0
        assert "(refreshed from token-service)" in result.output

    def test_no_verbose_footer_at_default_verbosity(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache_with_pending_two_factor(tmp_path)
        stub_two_factor = mock()
        when(stub_two_factor).get_token_status(_TOKEN_ID, "bearer").thenReturn(
            TokenStatus.APPROVED
        )
        _stub_make_client_with_transactions(stub_two_factor, 0)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", "status"],
        )

        assert result.exit_code == 0
        assert "(refreshed from token-service)" not in result.output

    def test_verbose_shows_cache_only_footer_when_bearer_invalid(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache_with_pending_two_factor_expired_bearer(tmp_path)
        stub_two_factor = mock()
        _stub_make_client_with_transactions(stub_two_factor, 0)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "-v", "auth", "2fa", "status"],
        )

        assert result.exit_code == 0
        assert "(cache only — bearer invalid)" in result.output

    def test_bearer_invalid_skips_refresh_shows_cached_fields_prints_hint(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache_with_pending_two_factor_expired_bearer(tmp_path)
        stub_two_factor = mock()
        _stub_make_client_with_transactions(stub_two_factor, 0)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", "status"],
        )

        assert result.exit_code == 0
        assert "bearer token invalid; 2FA status was not refreshed" in result.output
        assert _TOKEN_ID in result.output
        assert "PENDING" in result.output
        verify(stub_two_factor, times=0).get_token_status(...)

    def test_get_token_status_401_evicts_cache_prints_message_exits_zero(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache_with_pending_two_factor(tmp_path)
        stub_two_factor = mock()
        when(stub_two_factor).get_token_status(_TOKEN_ID, "bearer").thenRaise(
            TwoFactorTokenExpiredError("expired")
        )
        _stub_make_client_with_transactions(stub_two_factor, 0)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", "status"],
        )

        assert result.exit_code == 0
        assert "2FA token expired server-side" in result.output
        assert "cleared from cache" in result.output
        cache = FileTokenCache(tmp_path)
        cached = cache.load(_ACCOUNT_KEY)
        assert cached is not None
        assert cached.two_factor is None


class TestTwoFactorRefresh:
    def test_refresh_calls_patch_persists_expiry_and_reports_it(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache_with_two_factor(tmp_path)
        new_exp = _TWO_FACTOR_EXP + 1800
        new_token = Token(
            id=_TOKEN_ID,
            status=TokenStatus.APPROVED,
            iat=_TWO_FACTOR_IAT,
            exp=new_exp,
        )
        stub_two_factor = mock()
        when(stub_two_factor).refresh_token(_TOKEN_ID, "bearer").thenReturn(new_token)
        _stub_make_client_returning(stub_two_factor)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", "refresh"],
        )

        assert result.exit_code == 0
        assert str(new_exp) in result.output
        cache = FileTokenCache(tmp_path)
        cached = cache.load(_ACCOUNT_KEY)
        assert cached is not None
        assert cached.two_factor is not None
        assert cached.two_factor.exp == new_exp

    def test_refresh_404_exits_nonzero_with_token_gone_message(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache_with_two_factor(tmp_path)
        stub_two_factor = mock()
        when(stub_two_factor).refresh_token(_TOKEN_ID, "bearer").thenRaise(
            NotFoundError("not found")
        )
        _stub_make_client_returning(stub_two_factor)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", "refresh"],
        )

        assert result.exit_code != 0
        assert "sbplus auth 2fa" in result.output
        assert "create" in result.output

    def test_refresh_401_exits_nonzero_with_rejected_message(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache_with_two_factor(tmp_path)
        stub_two_factor = mock()
        when(stub_two_factor).refresh_token(_TOKEN_ID, "bearer").thenRaise(
            AuthenticationError("rejected")
        )
        _stub_make_client_returning(stub_two_factor)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", "refresh"],
        )

        assert result.exit_code != 0
        assert "rejected" in result.output.lower()

    def test_refresh_no_cached_2fa_token_points_to_create(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache(tmp_path)  # bearer only, no two_factor
        stub_two_factor = mock()
        _stub_make_client_returning(stub_two_factor)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "2fa", "refresh"],
        )

        assert result.exit_code != 0
        assert "sbplus auth 2fa create" in result.output
