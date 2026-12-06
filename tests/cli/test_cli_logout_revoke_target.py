"""Each credential ``auth logout`` removes is revoked at its own authorization server.

Only the network is fake; the client factory, the OAuth client and the logout
form run for real, so these tests observe where the request goes and what it
carries rather than which helper was called.
"""

from typing import Optional
from urllib.parse import parse_qs

import httpx
import pytest

from smartbroker_plus_sdk import (
    CachedToken,
    Environment,
    FileTokenCache,
    IssuerBinding,
    TokenResponse,
    resolve_environment,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._seeding import (
    NamedEnv,
    SeededCredential,
    Seeder,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)
from tests.cli._selector_conflict import (
    PROD_AUTH_BASE,
    SAND_AUTH_BASE,
    cache_files,
    selector_conflict,
)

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
_PROD_SECRET = "secret-prod"  # pragma: allowlist secret
_FORK_SECRET = "secret-fork"  # pragma: allowlist secret
_NOT_REVOKED = "could not end the server session"
_REMOVED_LOCALLY = (
    "is removed locally. No request was sent to end its server session;"
    " it may still be open."
)
_UNSET_HINT = "Drop --client-secret or unset SMARTBROKER_CLIENT_SECRET"
_URL_USER = "made-up-user"
_URL_PASSWORD = "made-up-password"  # pragma: allowlist secret


def _with_userinfo(url: str) -> str:
    return url.replace("://", f"://{_URL_USER}:{_URL_PASSWORD}@", 1)


_PROD_REFUSED = selector_conflict(
    f"prod ({_CLIENT_ID} @ {_PROD_URL})", PROD_AUTH_BASE, SAND_AUTH_BASE
)


def _cache_credential(
    seed: Seeder,
    base_url: str,
    alias: str,
    environment: Optional[NamedEnv],
    secret: Optional[str] = None,
) -> SeededCredential:
    """Seed a credential; ``environment=None`` stores no prefs row."""
    if environment is None:
        return seed.without_prefs(
            base_url,
            client_id=_CLIENT_ID,
            active=False,
            client_secret=secret,
            access_token=f"access-{alias}",
            refresh_token=f"refresh-{alias}",
        )
    return seed.credential(
        environment,
        base_url=base_url,
        client_id=_CLIENT_ID,
        alias=alias,
        active=False,
        client_secret=secret,
    )


def _set_active(seed: Seeder, credential: SeededCredential) -> None:
    seed.activate(credential)


def _logout(sbplus: Sbplus, *args: str, **env: str) -> CliResult:
    return sbplus(*args, env=env)


_Form = dict[str, list[str]]


def _sent(requests: list[httpx.Request]) -> dict[str, _Form]:
    return {str(req.url): parse_qs(req.content.decode("utf-8")) for req in requests}


def _assert_form(form: dict[str, list[str]], alias: str) -> None:
    assert form["client_id"] == [_CLIENT_ID]
    assert form["client_secret"] == [f"secret-{alias}"]
    assert form["refresh_token"] == [f"refresh-{alias}"]


class TestSelectorNamingAnotherServer:
    """A selector naming another server refuses logout before anything changes."""

    def test_the_active_credential_is_kept_under_another_env(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
    ) -> None:
        prod = _cache_credential(seed, _PROD_URL, "prod", "prod", "secret-prod")
        _set_active(seed, prod)
        before = cache_files(seed)

        result = _logout(sbplus, "--env", "sand", "auth", "logout")

        assert result.exit_code == 2, result.output
        assert _PROD_REFUSED in result.flat_stderr
        assert broker.requests == []
        assert cache_files(seed) == before

    @pytest.mark.parametrize(
        "env",
        [
            {"SMARTBROKER_ENV": "sand"},
            {"SMARTBROKER_AUTH_BASE_URL": SAND_AUTH_BASE},
        ],
        ids=["environment", "auth-base-url"],
    )
    def test_a_named_alias_is_kept_under_an_exported_selector(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        env: dict[str, str],
    ) -> None:
        sand = _cache_credential(seed, _SAND_URL, "sand", "sand", "secret-sand")
        _cache_credential(seed, _PROD_URL, "prod", "prod", "secret-prod")
        _set_active(seed, sand)
        before = cache_files(seed)

        result = _logout(sbplus, "auth", "logout", "prod", **env)

        assert result.exit_code == 2, result.output
        assert _PROD_REFUSED in result.flat_stderr
        assert broker.requests == []
        assert cache_files(seed) == before

    @pytest.mark.parametrize(
        "options",
        [("--env", "sand"), ("--auth-base-url", _FOREIGN_AUTH_BASE)],
        ids=["conflicting-with-one", "conflicting-with-every"],
    )
    def test_all_removes_nothing_when_one_credential_conflicts(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        options: tuple[str, ...],
    ) -> None:
        sand = _cache_credential(seed, _SAND_URL, "sand", "sand", "secret-sand")
        _cache_credential(seed, _PROD_URL, "prod", "prod", "secret-prod")
        _set_active(seed, sand)
        before = cache_files(seed)

        result = _logout(sbplus, *options, "auth", "logout", "--all")

        assert result.exit_code == 2, result.output
        assert "was issued by" in result.flat_stderr
        assert broker.requests == []
        assert cache_files(seed) == before

    def test_all_removes_nothing_when_a_credential_without_a_token_conflicts(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
    ) -> None:
        sand = _cache_credential(seed, _SAND_URL, "sand", "sand", "secret-sand")
        prod = _cache_credential(seed, _PROD_URL, "prod", "prod", "secret-prod")
        FileTokenCache(seed.cache_dir).delete(prod.key)
        _set_active(seed, sand)
        before = cache_files(seed)

        result = _logout(sbplus, "--env", "sand", "auth", "logout", "--all")

        assert result.exit_code == 2, result.output
        assert _PROD_REFUSED in result.flat_stderr
        assert broker.requests == []
        assert cache_files(seed) == before


class TestRefusalOrder:
    """Which refusal logout gives when more than one applies."""

    @pytest.mark.parametrize("argv", [(), ("--all",)], ids=["active", "all"])
    def test_the_selector_is_refused_before_the_supplied_secret(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        argv: tuple[str, ...],
    ) -> None:
        prod = _cache_credential(seed, _PROD_URL, "prod", "prod", _PROD_SECRET)
        _set_active(seed, prod)
        before = cache_files(seed)

        result = _logout(
            sbplus,
            "--env",
            "sand",
            "auth",
            "logout",
            *argv,
            SMARTBROKER_CLIENT_SECRET=_SUPPLIED_SECRET,
        )

        assert result.exit_code == 2, result.output
        assert _PROD_REFUSED in result.flat_stderr
        assert "is not the one bound to" not in result.flat_stderr
        assert broker.requests == []
        assert cache_files(seed) == before


class TestRefusalHidesUrlCredentials:
    @pytest.mark.parametrize(
        ("stored", "selected"),
        [
            (_FOREIGN_AUTH_BASE, _with_userinfo(SAND_AUTH_BASE)),
            (_with_userinfo(_FOREIGN_AUTH_BASE), SAND_AUTH_BASE),
        ],
        ids=["selector", "stored"],
    )
    def test_a_refusal_never_shows_credentials_embedded_in_a_url(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        stored: str,
        selected: str,
    ) -> None:
        seed.custom_server(stored, base_url=_with_userinfo(_PROD_URL), alias="fork")

        result = _logout(sbplus, "--auth-base-url", selected, "auth", "logout")

        assert result.exit_code == 2, result.output
        assert "was issued by" in result.flat_stderr
        assert _URL_USER not in result.output
        assert _URL_PASSWORD not in result.output
        assert broker.requests == []

    def test_a_refusal_shows_only_scheme_host_and_path_of_a_url(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
    ) -> None:
        seed.custom_server(_FOREIGN_AUTH_BASE, base_url=_PROD_URL, alias="fork")

        result = _logout(
            sbplus,
            "--auth-base-url",
            f"{SAND_AUTH_BASE}?code=made-up-code#state=made-up-state",
            "auth",
            "logout",
        )

        assert result.exit_code == 2, result.output
        assert f"name {SAND_AUTH_BASE}." in result.flat_stderr
        assert "made-up-code" not in result.output
        assert "made-up-state" not in result.output
        assert broker.requests == []

    def test_a_malformed_selector_is_refused_without_echoing_it(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
    ) -> None:
        seed.custom_server(_FOREIGN_AUTH_BASE, base_url=_PROD_URL, alias="fork")

        result = _logout(
            sbplus, "--auth-base-url", "https://[made-up-host", "auth", "logout"
        )

        assert result.exit_code == 2, result.output
        assert "name an invalid URL." in result.flat_stderr
        assert "made-up-host" not in result.output
        assert broker.requests == []


class TestSelectorNamingTheOwnServer:
    """A selector agreeing with every target's stored server changes nothing."""

    @pytest.mark.parametrize(
        "argv", [(), ("prod",), ("--all",)], ids=["active", "alias", "all"]
    )
    @pytest.mark.parametrize(
        ("options", "env"),
        [
            (("--env", "prod"), {}),
            ((), {"SMARTBROKER_AUTH_BASE_URL": PROD_AUTH_BASE}),
            (("--env", "sand", "--auth-base-url", PROD_AUTH_BASE), {}),
        ],
        ids=["env", "auth-base-url", "auth-base-url-wins-over-env"],
    )
    def test_the_credential_is_revoked_at_its_own_server(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        argv: tuple[str, ...],
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        prod = _cache_credential(seed, _PROD_URL, "prod", "prod", "secret-prod")
        _set_active(seed, prod)

        result = sbplus(*options, "auth", "logout", *argv, env=env)

        assert result.exit_code == 0, result.output
        sent = _sent(broker.requests)
        assert list(sent) == [_PROD_LOGOUT]
        _assert_form(sent[_PROD_LOGOUT], "prod")
        assert seed.cached_keys() == []
        assert seed.active() is None

    def test_a_custom_server_named_by_auth_base_url_is_revoked(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
    ) -> None:
        seed.custom_server(
            _FOREIGN_AUTH_BASE,
            base_url=_PROD_URL,
            client_id=_CLIENT_ID,
            alias="fork",
            client_secret=_FORK_SECRET,
            access_token="access-fork",
            refresh_token="refresh-fork",
        )

        result = _logout(
            sbplus, "--auth-base-url", _FOREIGN_AUTH_BASE, "auth", "logout"
        )

        assert result.exit_code == 0, result.output
        sent = _sent(broker.requests)
        logout_url = f"{_FOREIGN_AUTH_BASE}/protocol/openid-connect/logout"
        assert list(sent) == [logout_url]
        _assert_form(sent[logout_url], "fork")
        assert seed.cached_keys() == []


class TestNothingToRevokeWith:
    def test_a_non_active_credential_without_a_cached_secret_is_not_revoked(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
    ) -> None:
        sand = _cache_credential(seed, _SAND_URL, "sand", "sand", "secret-sand")
        prod = _cache_credential(seed, _PROD_URL, "prod", "prod", secret=None)
        _set_active(seed, sand)

        result = _logout(sbplus, "auth", "logout", "prod")

        assert result.exit_code == 0, result.output
        assert broker.requests == []
        assert _NOT_REVOKED in result.stderr
        assert ".. The local credential" not in result.flat_stderr
        assert "refresh-prod" not in result.output
        assert seed.token(prod) is None

    def test_a_non_active_credential_without_stored_endpoints_is_not_revoked(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
    ) -> None:
        sand = _cache_credential(seed, _SAND_URL, "sand", "sand", "secret-sand")
        _cache_credential(seed, _PROD_URL, "prod", None, "secret-prod")
        _set_active(seed, sand)

        result = _logout(sbplus, "auth", "logout", "--all", SMARTBROKER_ENV="sand")

        assert result.exit_code == 0, result.output
        assert list(_sent(broker.requests)) == [_SAND_LOGOUT]
        assert _NOT_REVOKED not in result.stderr
        assert _REMOVED_LOCALLY in result.flat_stderr
        assert "secret-prod" not in result.output
        assert "refresh-prod" not in result.output
        assert seed.cached_keys() == []

    def test_the_active_credential_without_stored_endpoints_is_not_revoked(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
    ) -> None:
        sand = _cache_credential(seed, _SAND_URL, "sand", None, "secret-sand")
        _set_active(seed, sand)

        result = _logout(
            sbplus, "auth", "logout", SMARTBROKER_AUTH_BASE_URL=_FOREIGN_AUTH_BASE
        )

        assert result.exit_code == 0, result.output
        assert broker.requests == []
        assert _NOT_REVOKED not in result.stderr
        assert _REMOVED_LOCALLY in result.flat_stderr
        assert "secret-sand" not in result.output
        assert "refresh-sand" not in result.output
        assert seed.token(sand) is None


class TestSuppliedSecret:
    """Logout binds no secret: a supplied one may only repeat each target's own."""

    @pytest.mark.parametrize(
        "prod_secret", ["secret-prod", None], ids=["differing", "unbound"]
    )
    @pytest.mark.parametrize(
        "argv", [(), ("prod",), ("--all",)], ids=["active", "alias", "all"]
    )
    def test_a_secret_bound_to_no_target_is_refused_before_anything_is_removed(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        prod_secret: Optional[str],
        argv: tuple[str, ...],
    ) -> None:
        _cache_credential(seed, _SAND_URL, "sand", "sand", _SUPPLIED_SECRET)
        prod = _cache_credential(seed, _PROD_URL, "prod", "prod", prod_secret)
        _set_active(seed, prod)
        keys = seed.cached_keys()

        result = _logout(
            sbplus, "auth", "logout", *argv, SMARTBROKER_CLIENT_SECRET=_SUPPLIED_SECRET
        )

        assert result.exit_code == 2, result.output
        assert broker.requests == []
        assert seed.cached_keys() == keys
        assert seed.active() is not None
        assert f"prod ({_CLIENT_ID} @ {_PROD_URL})" in result.flat_stderr
        assert _UNSET_HINT in result.flat_stderr
        assert "--rotate-client-secret" not in result.flat_stderr
        assert _SUPPLIED_SECRET not in result.output
        assert "secret-prod" not in result.output

    def test_a_secret_for_a_row_without_preferences_points_at_unsetting_it(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
    ) -> None:
        # Given a cached pair with no preferences row and no cached secret
        fork = _cache_credential(seed, _SAND_URL, "fork", None, None)
        _set_active(seed, fork)
        keys = seed.cached_keys()

        # When it is logged out with a secret exported
        result = _logout(
            sbplus, "auth", "logout", SMARTBROKER_CLIENT_SECRET=_SUPPLIED_SECRET
        )

        # Then the refusal names the one way out that works, not a rotation
        assert result.exit_code == 2, result.output
        assert broker.requests == []
        assert seed.cached_keys() == keys
        assert _UNSET_HINT in result.flat_stderr
        assert "--rotate-client-secret" not in result.flat_stderr
        assert _SUPPLIED_SECRET not in result.output

    @pytest.mark.parametrize("argv", [(), ("--all",)], ids=["active", "all"])
    def test_a_secret_equal_to_the_targets_own_revokes_with_it(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        argv: tuple[str, ...],
    ) -> None:
        prod = _cache_credential(seed, _PROD_URL, "prod", "prod", _PROD_SECRET)
        _set_active(seed, prod)

        result = _logout(
            sbplus, "auth", "logout", *argv, SMARTBROKER_CLIENT_SECRET=_PROD_SECRET
        )

        assert result.exit_code == 0, result.output
        sent = _sent(broker.requests)
        assert list(sent) == [_PROD_LOGOUT]
        _assert_form(sent[_PROD_LOGOUT], "prod")
        assert seed.cached_keys() == []


class TestSameAnswerOnEveryPath:
    """A row is revoked or refused the same way whichever logout reaches it."""

    @pytest.mark.parametrize("argv", [(), ("--all",)])
    def test_a_prefs_less_active_row_is_refused_alike(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        argv: tuple[str, ...],
    ) -> None:
        sand = _cache_credential(seed, _SAND_URL, "sand", None, "secret-sand")
        _set_active(seed, sand)

        result = _logout(sbplus, "auth", "logout", *argv)

        assert result.exit_code == 0, result.output
        assert broker.requests == []
        assert _NOT_REVOKED not in result.stderr
        assert _REMOVED_LOCALLY in result.flat_stderr
        assert seed.token(sand) is None


class TestRowAnApplicationBuilt:
    """A row an application builds with its binding is ended where it was issued."""

    @pytest.mark.parametrize(
        ("environment", "issuer"),
        [
            ("sand", resolve_environment(Environment.SAND).auth_url),
            (None, resolve_environment(Environment.SAND).auth_url),
            (None, _FOREIGN_AUTH_BASE),
        ],
        ids=["named-environment", "named-realm-only", "custom-server"],
    )
    def test_logout_ends_its_session_at_its_own_server(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        environment: Optional[str],
        issuer: str,
    ) -> None:
        # Given a row an application wrote with the token-response factory,
        # bound to the server that issued it, and no preferences row
        FileTokenCache(seed.cache_dir).save(
            f"{_SAND_URL}|{_CLIENT_ID}",
            CachedToken.from_token_response(
                TokenResponse(
                    access_token="access-app",
                    refresh_token="refresh-app",
                    expires_in=300,
                    token_type="Bearer",
                ),
                client_secret="secret-app",  # pragma: allowlist secret
                binding=IssuerBinding(issuer, environment=environment, alias="app"),
            ),
        )

        # When sbplus logs it out by the alias it was written with
        result = _logout(sbplus, "auth", "logout", "app")

        # Then its session is ended at that server, with its own pair
        assert result.exit_code == 0, result.output
        sent = _sent(broker.requests)
        logout_url = f"{issuer}/protocol/openid-connect/logout"
        assert list(sent) == [logout_url]
        _assert_form(sent[logout_url], "app")
        assert seed.cached_keys() == []
