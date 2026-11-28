"""Each credential ``auth logout`` removes is revoked at its own authorization server.

Only the network is fake; the client factory, the OAuth client and the logout
form run for real, so these tests observe where the request goes and what it
carries rather than which helper was called.
"""

from typing import Optional
from urllib.parse import parse_qs

import httpx
import pytest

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


class TestOwnAuthorizationServer:
    def test_a_named_alias_ignores_the_exported_environment(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
    ) -> None:
        sand = _cache_credential(seed, _SAND_URL, "sand", "sand", "secret-sand")
        _cache_credential(seed, _PROD_URL, "prod", "prod", "secret-prod")
        _set_active(seed, sand)

        result = _logout(sbplus, "auth", "logout", "prod", SMARTBROKER_ENV="sand")

        assert result.exit_code == 0, result.output
        sent = _sent(broker.requests)
        assert list(sent) == [_PROD_LOGOUT]
        _assert_form(sent[_PROD_LOGOUT], "prod")

    def test_all_ignores_a_global_auth_base_url(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
    ) -> None:
        sand = _cache_credential(seed, _SAND_URL, "sand", "sand", "secret-sand")
        _cache_credential(seed, _PROD_URL, "prod", "prod", "secret-prod")
        _set_active(seed, sand)

        result = _logout(
            sbplus,
            "--auth-base-url",
            _FOREIGN_AUTH_BASE,
            "auth",
            "logout",
            "--all",
        )

        assert result.exit_code == 0, result.output
        sent = _sent(broker.requests)
        assert sorted(sent) == sorted([_SAND_LOGOUT, _PROD_LOGOUT])
        _assert_form(sent[_SAND_LOGOUT], "sand")
        _assert_form(sent[_PROD_LOGOUT], "prod")

    def test_the_active_credential_ignores_a_global_env(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
    ) -> None:
        prod = _cache_credential(seed, _PROD_URL, "prod", "prod", "secret-prod")
        _set_active(seed, prod)

        result = _logout(sbplus, "--env", "sand", "auth", "logout")

        assert result.exit_code == 0, result.output
        sent = _sent(broker.requests)
        assert list(sent) == [_PROD_LOGOUT]
        _assert_form(sent[_PROD_LOGOUT], "prod")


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

        result = _logout(
            sbplus, "auth", "logout", "prod", SMARTBROKER_CLIENT_SECRET=_SUPPLIED_SECRET
        )

        assert result.exit_code == 0, result.output
        assert broker.requests == []
        assert _NOT_REVOKED in result.stderr
        assert _SUPPLIED_SECRET not in result.output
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

        result = _logout(sbplus, "auth", "logout", "--all", SMARTBROKER_ENV="prod")

        assert result.exit_code == 0, result.output
        assert list(_sent(broker.requests)) == [_SAND_LOGOUT]
        assert _NOT_REVOKED in result.stderr
        assert "secret-prod" not in result.output
        assert "refresh-prod" not in result.output
        assert seed.cached_keys() == []

    def test_the_active_credential_falls_back_to_the_supplied_secret(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
    ) -> None:
        prod = _cache_credential(seed, _PROD_URL, "prod", "prod", secret=None)
        _set_active(seed, prod)

        result = _logout(
            sbplus, "auth", "logout", SMARTBROKER_CLIENT_SECRET=_SUPPLIED_SECRET
        )

        assert result.exit_code == 0, result.output
        sent = _sent(broker.requests)
        assert list(sent) == [_PROD_LOGOUT]
        assert sent[_PROD_LOGOUT]["client_secret"] == [_SUPPLIED_SECRET]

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
        assert _NOT_REVOKED in result.stderr
        assert "secret-sand" not in result.output
        assert "refresh-sand" not in result.output
        assert seed.token(sand) is None


class TestReplacementSecret:
    def test_the_active_credential_uses_a_supplied_replacement_secret(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
    ) -> None:
        prod = _cache_credential(seed, _PROD_URL, "prod", "prod", "secret-prod")
        _set_active(seed, prod)

        result = _logout(
            sbplus, "auth", "logout", SMARTBROKER_CLIENT_SECRET=_SUPPLIED_SECRET
        )

        assert result.exit_code == 0, result.output
        sent = _sent(broker.requests)
        assert list(sent) == [_PROD_LOGOUT]
        assert sent[_PROD_LOGOUT]["client_secret"] == [_SUPPLIED_SECRET]

    def test_all_gives_the_replacement_to_the_active_credential_only(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
    ) -> None:
        _cache_credential(seed, _SAND_URL, "sand", "sand", "secret-sand")
        prod = _cache_credential(seed, _PROD_URL, "prod", "prod", "secret-prod")
        _set_active(seed, prod)

        result = _logout(
            sbplus,
            "auth",
            "logout",
            "--all",
            SMARTBROKER_CLIENT_SECRET=_SUPPLIED_SECRET,
        )

        assert result.exit_code == 0, result.output
        sent = _sent(broker.requests)
        assert sent[_PROD_LOGOUT]["client_secret"] == [_SUPPLIED_SECRET]
        _assert_form(sent[_SAND_LOGOUT], "sand")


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
        assert _NOT_REVOKED in result.stderr
        assert "No authorization server is stored" in result.flat_stderr
        assert seed.token(sand) is None
