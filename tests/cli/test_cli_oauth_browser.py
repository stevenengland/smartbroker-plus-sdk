"""Tests for the OAuth browser callback server."""

import webbrowser

import pytest
from mockito import mock, when

import smartbroker_plus_sdk._cli._oauth_browser as browser_mod
from smartbroker_plus_sdk._cli._oauth_browser import wait_for_authorization_code
from smartbroker_plus_sdk._exceptions import AuthenticationError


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
        fake_server = mock()
        when(webbrowser).open(...).thenReturn(True)
        when(browser_mod).HTTPServer(..., ...).thenReturn(fake_server)
        with pytest.raises(AuthenticationError, match="timed out"):
            wait_for_authorization_code(
                redirect_uri="http://127.0.0.1:8765/callback",
                state="some-state",
                auth_url="http://example.com/auth",
            )

    def test_accepts_localhost(self) -> None:
        fake_server = mock()
        when(webbrowser).open(...).thenReturn(True)
        when(browser_mod).HTTPServer(..., ...).thenReturn(fake_server)
        with pytest.raises(AuthenticationError, match="timed out"):
            wait_for_authorization_code(
                redirect_uri="http://localhost:8766/callback",
                state="some-state",
                auth_url="http://example.com/auth",
            )
