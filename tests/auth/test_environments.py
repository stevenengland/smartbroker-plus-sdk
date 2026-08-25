"""Tests for the public resolve_custom_environment()."""

from smartbroker_plus_sdk import (
    AuthEndpoints,
    resolve_custom_environment,
)

_AUTH_BASE = "https://sso.example.com/realms/myapp"
_TOKEN_URL = "https://sso.example.com/realms/myapp/protocol/openid-connect/token"
_LOGOUT_URL = "https://sso.example.com/realms/myapp/protocol/openid-connect/logout"


class TestResolveCustom:
    def test_returns_auth_endpoints_instance(self) -> None:
        assert isinstance(resolve_custom_environment(_AUTH_BASE), AuthEndpoints)

    def test_token_url_ends_with_oidc_token_suffix(self) -> None:
        endpoints = resolve_custom_environment(_AUTH_BASE)
        assert endpoints.token_url == _TOKEN_URL

    def test_logout_url_ends_with_oidc_logout_suffix(self) -> None:
        endpoints = resolve_custom_environment(_AUTH_BASE)
        assert endpoints.logout_url == _LOGOUT_URL

    def test_api_base_url_equals_auth_base(self) -> None:
        endpoints = resolve_custom_environment(_AUTH_BASE)
        assert endpoints.api_base_url == _AUTH_BASE

    def test_auth_url_equals_auth_base(self) -> None:
        endpoints = resolve_custom_environment(_AUTH_BASE)
        assert endpoints.auth_url == _AUTH_BASE

    def test_default_redirect_uri_is_the_loopback_the_cli_has_always_used(
        self,
    ) -> None:
        # A custom auth server registers no loopback URI this SDK knows of,
        # so a custom login keeps the address it has always been given.
        endpoints = resolve_custom_environment(_AUTH_BASE)
        assert endpoints.default_redirect_uri == "http://127.0.0.1:8765/callback"
