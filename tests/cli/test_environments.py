"""Tests for the public Environment enum, AuthEndpoints and resolve_environment()."""

from urllib.parse import urlsplit

import pytest

from smartbroker_plus_sdk import (
    AuthEndpoints,
    Environment,
    build_authorize_url,
    resolve_custom_environment,
    resolve_environment,
)
from tests._seeding import (
    Seeder,
)
from tests.cli._harness import (
    Sbplus,
)

_SAND_API = "https://api.sand.paas.winning.wocio.de"
_SAND_AUTH = "https://auth.sand.paas.winning.wocio.de/realms/smartbroker"
_SAND_TOKEN = (
    "https://auth.sand.paas.winning.wocio.de/realms/smartbroker"
    "/protocol/openid-connect/token"
)
_SAND_LOGOUT = (
    "https://auth.sand.paas.winning.wocio.de/realms/smartbroker"
    "/protocol/openid-connect/logout"
)

_PROD_API = "https://api.smartbrokerplus.de"
_PROD_AUTH = "https://secure.smartbrokerplus.de/realms/smartbroker"
_PROD_TOKEN = (
    "https://secure.smartbrokerplus.de/realms/smartbroker"
    "/protocol/openid-connect/token"
)
_PROD_LOGOUT = (
    "https://secure.smartbrokerplus.de/realms/smartbroker"
    "/protocol/openid-connect/logout"
)


class TestResolveSand:
    def test_returns_correct_api_base_url(self) -> None:
        endpoints = resolve_environment(Environment.SAND)
        assert endpoints.api_base_url == _SAND_API

    def test_returns_correct_auth_url(self) -> None:
        endpoints = resolve_environment(Environment.SAND)
        assert endpoints.auth_url == _SAND_AUTH

    def test_returns_correct_token_url(self) -> None:
        endpoints = resolve_environment(Environment.SAND)
        assert endpoints.token_url == _SAND_TOKEN

    def test_returns_correct_logout_url(self) -> None:
        endpoints = resolve_environment(Environment.SAND)
        assert endpoints.logout_url == _SAND_LOGOUT

    def test_returns_auth_endpoints_instance(self) -> None:
        assert isinstance(resolve_environment(Environment.SAND), AuthEndpoints)


class TestResolveProd:
    def test_returns_correct_api_base_url(self) -> None:
        endpoints = resolve_environment(Environment.PROD)
        assert endpoints.api_base_url == _PROD_API

    def test_returns_correct_auth_url(self) -> None:
        endpoints = resolve_environment(Environment.PROD)
        assert endpoints.auth_url == _PROD_AUTH

    def test_returns_correct_token_url(self) -> None:
        endpoints = resolve_environment(Environment.PROD)
        assert endpoints.token_url == _PROD_TOKEN

    def test_returns_correct_logout_url(self) -> None:
        endpoints = resolve_environment(Environment.PROD)
        assert endpoints.logout_url == _PROD_LOGOUT


_OVERRIDE_AUTH_BASE = "https://example.test/realms/x"


class TestResolveOverride:
    def test_auth_url_uses_override(self) -> None:
        endpoints = resolve_environment(
            Environment.SAND, override_auth_base=_OVERRIDE_AUTH_BASE
        )
        assert endpoints.auth_url == _OVERRIDE_AUTH_BASE

    def test_token_url_uses_override(self) -> None:
        endpoints = resolve_environment(
            Environment.SAND, override_auth_base=_OVERRIDE_AUTH_BASE
        )
        assert endpoints.token_url == (
            "https://example.test/realms/x/protocol/openid-connect/token"
        )

    def test_logout_url_uses_override(self) -> None:
        endpoints = resolve_environment(
            Environment.SAND, override_auth_base=_OVERRIDE_AUTH_BASE
        )
        assert endpoints.logout_url == (
            "https://example.test/realms/x/protocol/openid-connect/logout"
        )

    def test_api_base_url_unchanged_with_override(self) -> None:
        endpoints = resolve_environment(
            Environment.SAND, override_auth_base=_OVERRIDE_AUTH_BASE
        )
        assert endpoints.api_base_url == _SAND_API

    def test_override_works_for_prod_too(self) -> None:
        endpoints = resolve_environment(
            Environment.PROD, override_auth_base=_OVERRIDE_AUTH_BASE
        )
        assert endpoints.api_base_url == _PROD_API
        assert endpoints.auth_url == _OVERRIDE_AUTH_BASE

    def test_override_displaces_the_environment_loopback(self) -> None:
        # Given an environment whose own loopback differs from the custom one
        overridden = resolve_environment(
            Environment.PROD, override_auth_base=_OVERRIDE_AUTH_BASE
        )

        # Then the redirect URI is the one a custom authority resolves to
        assert (
            overridden.default_redirect_uri
            == resolve_custom_environment(_OVERRIDE_AUTH_BASE).default_redirect_uri
        )


class TestProductionAuthorizeUrl:
    def test_the_authorization_url_targets_the_production_authority(self) -> None:
        # Given the endpoints production resolves to
        endpoints = resolve_environment(Environment.PROD)

        # When a login builds its authorization URL
        url = build_authorize_url(
            endpoints,
            client_id="sbplus-cli",
            redirect_uri=endpoints.default_redirect_uri,
            code_challenge="E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM",  # pragma: allowlist secret
            state="the-state",
        )

        # Then the browser is sent to the authority production actually runs
        assert urlsplit(url).netloc == "secure.smartbrokerplus.de"

    def test_the_production_default_redirect_uri_is_the_registered_loopback(
        self,
    ) -> None:
        assert (
            resolve_environment(Environment.PROD).default_redirect_uri
            == "http://127.0.0.1:9442/reachme"
        )

    def test_the_sandbox_default_redirect_uri_is_unchanged(self) -> None:
        assert (
            resolve_environment(Environment.SAND).default_redirect_uri
            == "http://127.0.0.1:8765/callback"
        )


class TestEveryEnvironmentIsDeclared:
    """The endpoint table is stated per environment, so nothing keeps it whole.

    A member added to ``Environment`` without its own row fails at the first
    call that needs it, and an environment the CLI does not reserve as an
    alias would let ``auth use <env>`` fall through to an ordinary alias
    lookup. Both are pinned here so the omission is named where it is made.
    """

    @pytest.mark.parametrize("env", list(Environment))
    def test_the_environment_resolves_to_endpoints(self, env: Environment) -> None:
        assert isinstance(resolve_environment(env), AuthEndpoints)

    @pytest.mark.parametrize("env", list(Environment))
    def test_every_environment_is_a_reserved_alias(
        self, sbplus: Sbplus, seed: Seeder, env: Environment
    ) -> None:
        seed.custom_server(
            "https://sso.example.test/realms/x", base_url="https://api.example.test"
        )

        result = sbplus("auth", "use", env.value)

        assert result.exit_code == 1
        canonical = resolve_environment(env).api_base_url
        assert (
            f"Reserved alias {env.value!r} resolves to {canonical} "
            "but no matching credential is cached. "
            f"Run 'sbplus auth login --env {env.value}' first."
        ) in result.flat_stderr
