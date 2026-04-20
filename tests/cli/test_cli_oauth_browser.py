"""Tests for the OAuth browser callback server."""

import pytest

from smartbroker_plus_api._cli._oauth_browser import wait_for_authorization_code
from smartbroker_plus_api._exceptions import AuthenticationError


class TestLoopbackValidation:
    def test_rejects_non_loopback_host(self) -> None:
        with pytest.raises(AuthenticationError, match="loopback"):
            wait_for_authorization_code(
                redirect_uri="http://0.0.0.0:8765/callback",
                state="some-state",
                auth_url="http://example.com/auth",
            )

    def test_rejects_public_hostname(self) -> None:
        with pytest.raises(AuthenticationError, match="loopback"):
            wait_for_authorization_code(
                redirect_uri="http://evil.example.com:8765/callback",
                state="some-state",
                auth_url="http://example.com/auth",
            )

    def test_accepts_127_0_0_1(self) -> None:
        """Valid loopback — should not raise before reaching server-bind step."""
        with pytest.raises(Exception) as exc_info:
            wait_for_authorization_code(
                redirect_uri="http://127.0.0.1:8765/callback",
                state="some-state",
                auth_url="http://example.com/auth",
                timeout=0.001,
            )
        assert not isinstance(exc_info.value, AuthenticationError) or (
            "loopback" not in str(exc_info.value)
        )

    def test_accepts_localhost(self) -> None:
        """Valid loopback — should not raise loopback error."""
        with pytest.raises(Exception) as exc_info:
            wait_for_authorization_code(
                redirect_uri="http://localhost:8765/callback",
                state="some-state",
                auth_url="http://example.com/auth",
                timeout=0.001,
            )
        assert not isinstance(exc_info.value, AuthenticationError) or (
            "loopback" not in str(exc_info.value)
        )
