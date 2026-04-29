"""Tests for _environments — Environment enum, AuthEndpoints, resolve()."""

from smartbroker_plus_sdk._auth._environments import AuthEndpoints, Environment, resolve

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

_PROD_API = "https://api.prod.paas.winning.wocio.de"
_PROD_AUTH = "https://auth.prod.paas.winning.wocio.de/realms/smartbroker"
_PROD_TOKEN = (
    "https://auth.prod.paas.winning.wocio.de/realms/smartbroker"
    "/protocol/openid-connect/token"
)
_PROD_LOGOUT = (
    "https://auth.prod.paas.winning.wocio.de/realms/smartbroker"
    "/protocol/openid-connect/logout"
)


class TestResolveSand:
    def test_returns_correct_api_base_url(self) -> None:
        endpoints = resolve(Environment.SAND)
        assert endpoints.api_base_url == _SAND_API

    def test_returns_correct_auth_url(self) -> None:
        endpoints = resolve(Environment.SAND)
        assert endpoints.auth_url == _SAND_AUTH

    def test_returns_correct_token_url(self) -> None:
        endpoints = resolve(Environment.SAND)
        assert endpoints.token_url == _SAND_TOKEN

    def test_returns_correct_logout_url(self) -> None:
        endpoints = resolve(Environment.SAND)
        assert endpoints.logout_url == _SAND_LOGOUT

    def test_returns_auth_endpoints_instance(self) -> None:
        assert isinstance(resolve(Environment.SAND), AuthEndpoints)


class TestResolveProd:
    def test_returns_correct_api_base_url(self) -> None:
        endpoints = resolve(Environment.PROD)
        assert endpoints.api_base_url == _PROD_API

    def test_returns_correct_auth_url(self) -> None:
        endpoints = resolve(Environment.PROD)
        assert endpoints.auth_url == _PROD_AUTH

    def test_returns_correct_token_url(self) -> None:
        endpoints = resolve(Environment.PROD)
        assert endpoints.token_url == _PROD_TOKEN

    def test_returns_correct_logout_url(self) -> None:
        endpoints = resolve(Environment.PROD)
        assert endpoints.logout_url == _PROD_LOGOUT


_OVERRIDE_AUTH_BASE = "https://example.test/realms/x"


class TestResolveOverride:
    def test_auth_url_uses_override(self) -> None:
        endpoints = resolve(Environment.SAND, override_auth_base=_OVERRIDE_AUTH_BASE)
        assert endpoints.auth_url == _OVERRIDE_AUTH_BASE

    def test_token_url_uses_override(self) -> None:
        endpoints = resolve(Environment.SAND, override_auth_base=_OVERRIDE_AUTH_BASE)
        assert endpoints.token_url == (
            "https://example.test/realms/x/protocol/openid-connect/token"
        )

    def test_logout_url_uses_override(self) -> None:
        endpoints = resolve(Environment.SAND, override_auth_base=_OVERRIDE_AUTH_BASE)
        assert endpoints.logout_url == (
            "https://example.test/realms/x/protocol/openid-connect/logout"
        )

    def test_api_base_url_unchanged_with_override(self) -> None:
        endpoints = resolve(Environment.SAND, override_auth_base=_OVERRIDE_AUTH_BASE)
        assert endpoints.api_base_url == _SAND_API

    def test_override_works_for_prod_too(self) -> None:
        endpoints = resolve(Environment.PROD, override_auth_base=_OVERRIDE_AUTH_BASE)
        assert endpoints.api_base_url == _PROD_API
        assert endpoints.auth_url == _OVERRIDE_AUTH_BASE
