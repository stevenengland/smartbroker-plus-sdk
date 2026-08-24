"""Tests for _client_factory — verifies context options reach the httpx client."""

import time
from pathlib import Path

import httpx
import pytest
from mockito import mock, verify, when

import smartbroker_plus_sdk._cli._client_factory as client_factory_mod
from smartbroker_plus_sdk import (
    CachedToken,
    FileTokenCache,
    SmartbrokerClient,
    TwoFactorTokenSource,
)
from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferences,
    CredentialPreferencesStore,
)
from smartbroker_plus_sdk._auth._environments import AuthEndpoints
from smartbroker_plus_sdk._cli._credential import Credential
from smartbroker_plus_sdk._cli._credential_resolver import build_prefs_store
from smartbroker_plus_sdk._cli._client_factory import make_client_no_auth
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._exceptions import CliConfigurationError

_SWITCH = "TWO_FACTOR_ENABLED"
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
    default_redirect_uri="http://127.0.0.1:8765/callback",
)


def _make_ctx(timeout: float = 30) -> CliContext:
    return CliContext(
        base_url=_BASE,
        environment="sand",
        client_id=_CLIENT_ID,
        timeout=timeout,
    )


def _make_account() -> Credential:
    return Credential(base_url=_BASE, client_id=_CLIENT_ID)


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


class TestBuildPrefsStore:
    def test_returns_account_preferences_store(self, tmp_path: Path) -> None:
        ctx = CliContext(cache_dir=str(tmp_path))
        store = build_prefs_store(ctx)
        assert isinstance(store, CredentialPreferencesStore)

    def test_store_path_is_under_cache_dir(self, tmp_path: Path) -> None:
        ctx = CliContext(cache_dir=str(tmp_path))
        store = build_prefs_store(ctx)
        assert store._path == tmp_path / "credential_prefs.json"


class TestResolveEndpointsPrefFallback:
    def _ctx_no_env(self, tmp_path: Path) -> CliContext:
        return CliContext(
            base_url=_BASE,
            client_id=_CLIENT_ID,
            cache_dir=str(tmp_path),
        )

    def test_falls_back_to_standard_pref(self, tmp_path: Path) -> None:
        prefs_store = CredentialPreferencesStore(tmp_path)
        prefs_store.save(
            f"{_BASE}|{_CLIENT_ID}",
            CredentialPreferences(
                schema_version=1, environment="sand", auth_base_override=None
            ),
        )
        ctx = self._ctx_no_env(tmp_path)
        credential = Credential(base_url=_BASE, client_id=_CLIENT_ID)
        endpoints = client_factory_mod._resolve_endpoints_or_raise(
            ctx, credential=credential
        )
        assert "sand" in endpoints.token_url

    def test_falls_back_to_custom_pref(self, tmp_path: Path) -> None:
        custom_base = "https://sso.example.com/realms/myapp"
        prefs_store = CredentialPreferencesStore(tmp_path)
        prefs_store.save(
            f"{_BASE}|{_CLIENT_ID}",
            CredentialPreferences(
                schema_version=1,
                environment=None,
                auth_base_override=custom_base,
            ),
        )
        ctx = self._ctx_no_env(tmp_path)
        credential = Credential(base_url=_BASE, client_id=_CLIENT_ID)
        endpoints = client_factory_mod._resolve_endpoints_or_raise(
            ctx, credential=credential
        )
        assert endpoints.token_url.startswith(custom_base)

    def test_raises_configuration_error_when_no_env_and_no_pref(
        self, tmp_path: Path
    ) -> None:
        ctx = self._ctx_no_env(tmp_path)
        credential = Credential(base_url=_BASE, client_id=_CLIENT_ID)
        with pytest.raises(CliConfigurationError) as excinfo:
            client_factory_mod._resolve_endpoints_or_raise(ctx, credential=credential)
        assert "No environment configured" in str(excinfo.value)
        assert "sbplus auth login" in str(excinfo.value)

    def test_resolver_does_not_import_typer_bad_parameter(self) -> None:
        """AC3: the resolver module no longer references ``typer.BadParameter``."""
        source = Path(client_factory_mod.__file__).read_text()
        assert "BadParameter" not in source

    def test_explicit_env_overrides_pref(self, tmp_path: Path) -> None:
        prefs_store = CredentialPreferencesStore(tmp_path)
        prefs_store.save(
            f"{_BASE}|{_CLIENT_ID}",
            CredentialPreferences(
                schema_version=1, environment="sand", auth_base_override=None
            ),
        )
        ctx = CliContext(
            base_url=_BASE,
            client_id=_CLIENT_ID,
            environment="prod",
            cache_dir=str(tmp_path),
        )
        credential = Credential(base_url=_BASE, client_id=_CLIENT_ID)
        endpoints = client_factory_mod._resolve_endpoints_or_raise(
            ctx, credential=credential
        )
        assert endpoints.token_url == (
            "https://secure.smartbrokerplus.de/realms/smartbroker"
            "/protocol/openid-connect/token"
        )


class TestPersistTokens:
    def test_persists_client_secret_from_oauth(self, tmp_path: Path) -> None:
        ctx = CliContext(
            base_url=_BASE,
            environment="sand",
            client_id=_CLIENT_ID,
            client_secret="my-secret",
            cache_dir=str(tmp_path),
        )
        account = _make_account()
        client = make_client_no_auth(ctx, account)
        client._oauth.seed_tokens("acc", "ref", expires_in=300)

        client_factory_mod.persist_tokens(client, ctx, account)

        cached = FileTokenCache(tmp_path).load(f"{_BASE}|{_CLIENT_ID}")
        assert cached is not None
        assert cached.client_secret == "my-secret"

    def test_preserves_existing_two_factor_token(self, tmp_path: Path) -> None:
        from smartbroker_plus_sdk._auth._token_cache._cached_token import (
            CachedTwoFactorToken,
        )

        ctx = CliContext(
            base_url=_BASE,
            environment="sand",
            client_id=_CLIENT_ID,
            cache_dir=str(tmp_path),
        )
        existing = CachedToken(
            access_token="old-access",
            refresh_token="old-refresh",
            expires_at=time.time() + 3600,
            two_factor=CachedTwoFactorToken(
                id="tok-id",
                status="APPROVED",
                iat=1,
                exp=2,
            ),
        )
        FileTokenCache(tmp_path).save(f"{_BASE}|{_CLIENT_ID}", existing)

        account = _make_account()
        client = make_client_no_auth(ctx, account)
        client._oauth.seed_tokens("acc", "ref", expires_in=300)
        client_factory_mod.persist_tokens(client, ctx, account)

        cached = FileTokenCache(tmp_path).load(f"{_BASE}|{_CLIENT_ID}")
        assert cached is not None
        assert cached.access_token == "acc"
        assert cached.two_factor is not None
        assert cached.two_factor.id == "tok-id"
        assert cached.two_factor.status == "APPROVED"

    def test_does_not_persist_empty_client_secret(self, tmp_path: Path) -> None:
        ctx = CliContext(
            base_url=_BASE,
            environment="sand",
            client_id=_CLIENT_ID,
            client_secret="",
            cache_dir=str(tmp_path),
        )
        account = _make_account()
        client = make_client_no_auth(ctx, account)
        client._oauth.seed_tokens("acc", "ref", expires_in=300)

        client_factory_mod.persist_tokens(client, ctx, account)

        cached = FileTokenCache(tmp_path).load(f"{_BASE}|{_CLIENT_ID}")
        assert cached is not None
        assert cached.client_secret is None


class TestMakeClientClientSecretFallback:
    def _seed_cache_with_secret(
        self,
        tmp_path: Path,
        cached_secret: str,
    ) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save(
            f"{_BASE}|{_CLIENT_ID}",
            CachedToken(
                access_token="acc",
                refresh_token="ref",
                expires_at=time.time() + 3600,
                client_secret=cached_secret,
            ),
        )
        when(client_factory_mod).require_active_credential(...).thenReturn(cache)
        when(client_factory_mod)._resolve_endpoints_or_raise(...).thenReturn(
            _SENTINEL_ENDPOINTS,
        )
        when(client_factory_mod).resolve_credential(...).thenReturn(_make_account())

    def test_uses_cached_secret_when_ctx_secret_empty(self, tmp_path: Path) -> None:
        self._seed_cache_with_secret(tmp_path, "cached-secret")
        ctx = CliContext(
            base_url=_BASE,
            environment="sand",
            client_id=_CLIENT_ID,
            client_secret="",
            cache_dir=str(tmp_path),
        )

        client = client_factory_mod.make_client(ctx)

        assert client._oauth._client_secret == "cached-secret"

    def test_ctx_secret_overrides_cached_secret(self, tmp_path: Path) -> None:
        self._seed_cache_with_secret(tmp_path, "cached-secret")
        ctx = CliContext(
            base_url=_BASE,
            environment="sand",
            client_id=_CLIENT_ID,
            client_secret="from-env",
            cache_dir=str(tmp_path),
        )

        client = client_factory_mod.make_client(ctx)

        assert client._oauth._client_secret == "from-env"


class TestMakeClientTokenUrl:
    def test_token_url_comes_from_resolve(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save(
            f"{_BASE}|{_CLIENT_ID}",
            CachedToken(
                access_token="acc",
                refresh_token="ref",
                expires_at=time.time() + 3600,
            ),
        )
        when(client_factory_mod).require_active_credential(...).thenReturn(cache)
        when(client_factory_mod)._resolve_endpoints_or_raise(...).thenReturn(
            _SENTINEL_ENDPOINTS,
        )
        account = _make_account()
        when(client_factory_mod).resolve_credential(...).thenReturn(account)

        client = client_factory_mod.make_client(_make_ctx())

        assert client._oauth._token_url == _SENTINEL_ENDPOINTS.token_url


class TestMakeClientWiresTwoFactorSource:
    """US1: a long-running CLI session reuses a single 2FA approval.

    `make_client` must install a cache-first ``TwoFactorTokenSource`` on
    the guarded HTTP transport so that subsequent guarded calls consult
    the cache instead of minting a fresh 2FA token per request.
    """

    def _seed_cache_with_two_factor(
        self,
        tmp_path: Path,
        token_id: str,
    ) -> FileTokenCache:
        from smartbroker_plus_sdk._auth._token_cache._cached_token import (
            CachedTwoFactorToken,
        )

        cache = FileTokenCache(tmp_path)
        cache.save(
            f"{_BASE}|{_CLIENT_ID}",
            CachedToken(
                access_token="acc",
                refresh_token="ref",
                expires_at=time.time() + 3600,
                two_factor=CachedTwoFactorToken(
                    id=token_id,
                    status="APPROVED",
                    iat=int(time.time()),
                    exp=int(time.time()) + 3600,
                ),
            ),
        )
        when(client_factory_mod).require_active_credential(...).thenReturn(cache)
        when(client_factory_mod)._resolve_endpoints_or_raise(...).thenReturn(
            _SENTINEL_ENDPOINTS,
        )
        when(client_factory_mod).resolve_credential(...).thenReturn(_make_account())
        return cache

    def test_make_client_installs_cache_first_two_factor_source(
        self, tmp_path: Path
    ) -> None:
        self._seed_cache_with_two_factor(tmp_path, "cached-2fa-id")

        client = client_factory_mod.make_client(_make_ctx())

        source = client._http_guard._two_factor_source
        assert source is not None
        assert source("any-bearer") == "cached-2fa-id"


class TestMakeClientPersistsImplicitRotation:
    """The CLI subscribes as credential owner, so a mid-command rotation lands.

    The exit-time persist in ``cli_error_handler`` covers a decorated
    command that returns normally. This covers the rest: the cache is
    already consistent by the time the rotation returns, without the
    ``finally`` block running at all.
    """

    def _seed_expired_cache(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save(
            f"{_BASE}|{_CLIENT_ID}",
            CachedToken(
                access_token="spent-access",
                refresh_token="spent-refresh",
                expires_at=time.time() - 1,
            ),
        )
        when(client_factory_mod).require_active_credential(...).thenReturn(cache)
        when(client_factory_mod)._resolve_endpoints_or_raise(...).thenReturn(
            _SENTINEL_ENDPOINTS,
        )
        when(client_factory_mod).resolve_credential(...).thenReturn(_make_account())

    def _rotated_response(self) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "access_token": "rotated-access",
                "refresh_token": "rotated-refresh",
                "expires_in": 300,
                "token_type": "Bearer",
            },
        )

    def test_implicit_refresh_writes_the_rotated_pair_to_the_cache(
        self, tmp_path: Path
    ) -> None:
        self._seed_expired_cache(tmp_path)
        ctx = CliContext(
            base_url=_BASE,
            environment="sand",
            client_id=_CLIENT_ID,
            cache_dir=str(tmp_path),
        )
        client = client_factory_mod.make_client(ctx)
        when(client._httpx).post(...).thenReturn(self._rotated_response())

        client.get_valid_access_token()

        stored = FileTokenCache(tmp_path).load(f"{_BASE}|{_CLIENT_ID}")
        assert stored is not None
        assert stored.access_token == "rotated-access"
        assert stored.refresh_token == "rotated-refresh"

    def test_the_next_client_presents_the_live_token_not_the_spent_one(
        self, tmp_path: Path
    ) -> None:
        self._seed_expired_cache(tmp_path)
        ctx = CliContext(
            base_url=_BASE,
            environment="sand",
            client_id=_CLIENT_ID,
            cache_dir=str(tmp_path),
        )
        first = client_factory_mod.make_client(ctx)
        when(first._httpx).post(...).thenReturn(self._rotated_response())
        first.get_valid_access_token()

        presented: list[str] = []
        second = client_factory_mod.make_client(ctx)

        def _capture(_url: str, data: dict[str, str]) -> httpx.Response:
            presented.append(data["refresh_token"])
            return self._rotated_response()

        when(second._httpx).post(...).thenAnswer(_capture)
        second.refresh_access_token()

        assert presented == ["rotated-refresh"]


def _disable_two_factor(monkeypatch: pytest.MonkeyPatch) -> None:
    factory = client_factory_mod
    monkeypatch.setattr(factory, _SWITCH, False)  # mockito-allow: module attr


class TestMakeClientWhenTwoFactorDisabled:
    """The migration switch keeps the factory from building a 2FA source."""

    def _seed_cache(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save(
            f"{_BASE}|{_CLIENT_ID}",
            CachedToken(
                access_token="acc",
                refresh_token="ref",
                expires_at=time.time() + 3600,
            ),
        )
        when(client_factory_mod).require_active_credential(...).thenReturn(cache)
        when(client_factory_mod)._resolve_endpoints_or_raise(...).thenReturn(
            _SENTINEL_ENDPOINTS,
        )
        when(client_factory_mod).resolve_credential(...).thenReturn(_make_account())

    def test_make_client_builds_no_cache_first_two_factor_source(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _disable_two_factor(monkeypatch)
        self._seed_cache(tmp_path)
        when(client_factory_mod).TwoFactorTokenSource(...).thenReturn(
            mock(TwoFactorTokenSource),
        )

        client_factory_mod.make_client(_make_ctx())

        verify(client_factory_mod, times=0).TwoFactorTokenSource(...)

    def test_make_client_installs_nothing_on_the_client(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _disable_two_factor(monkeypatch)
        self._seed_cache(tmp_path)
        when(SmartbrokerClient).set_two_factor_source(...).thenReturn(None)

        client_factory_mod.make_client(_make_ctx())

        verify(SmartbrokerClient, times=0).set_two_factor_source(...)
