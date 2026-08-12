"""Tests for the OAuth browser callback server."""

import socket
import threading
import time
import webbrowser
from contextlib import suppress
from typing import Optional
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest
from mockito import mock, when

import smartbroker_plus_sdk._cli._oauth_browser as browser_mod
from smartbroker_plus_sdk._cli._oauth_browser import wait_for_authorization_code
from smartbroker_plus_sdk import AuthenticationError


def _stall(*args: object) -> str:
    time.sleep(30)
    return "slow.example"


def _reserve_port() -> int:
    with socket.socket() as probe_socket:
        probe_socket.bind(("127.0.0.1", 0))
        return int(probe_socket.getsockname()[1])


def _probe_until_listening(port: int, deadline: float = 5.0) -> None:
    give_up_at = time.monotonic() + deadline
    while time.monotonic() < give_up_at:
        with socket.socket() as probe_socket:
            if probe_socket.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.01)
    raise AssertionError(f"callback server never listened on {port}")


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
        when(browser_mod).OAuthCallbackServer(..., ...).thenReturn(fake_server)
        with pytest.raises(AuthenticationError, match="timed out"):
            wait_for_authorization_code(
                redirect_uri="http://127.0.0.1:8765/callback",
                state="some-state",
                auth_url="http://example.com/auth",
                timeout=0.1,
            )

    def test_accepts_localhost(self) -> None:
        fake_server = mock()
        when(webbrowser).open(...).thenReturn(True)
        when(browser_mod).OAuthCallbackServer(..., ...).thenReturn(fake_server)
        with pytest.raises(AuthenticationError, match="timed out"):
            wait_for_authorization_code(
                redirect_uri="http://localhost:8766/callback",
                state="some-state",
                auth_url="http://example.com/auth",
                timeout=0.1,
            )


class TestStartup:
    def test_the_callback_port_listens_without_waiting_on_reverse_dns(self) -> None:
        # Given a host whose reverse DNS lookup stalls
        when(webbrowser).open(...).thenReturn(True)
        when(socket).getfqdn(...).thenAnswer(_stall)
        port = _reserve_port()

        def _await_callback() -> None:
            with suppress(AuthenticationError):
                wait_for_authorization_code(
                    redirect_uri=f"http://127.0.0.1:{port}/callback",
                    state="the-state",
                    auth_url="http://example.com/auth",
                    timeout=1.0,
                )

        # When the browser flow starts
        threading.Thread(target=_await_callback, daemon=True).start()

        # Then the callback port is accepting connections regardless
        _probe_until_listening(port, deadline=2.0)


class TestStrayRequests:
    def test_a_port_probe_before_the_callback_still_yields_the_code(self) -> None:
        # Given a callback server that a port forwarder has already probed
        when(webbrowser).open(...).thenReturn(True)
        port = _reserve_port()
        received: dict[str, Optional[str]] = {"code": None}

        def _await_callback() -> None:
            received["code"] = wait_for_authorization_code(
                redirect_uri=f"http://127.0.0.1:{port}/callback",
                state="the-state",
                auth_url="http://example.com/auth",
                timeout=5.0,
            )

        worker = threading.Thread(target=_await_callback, daemon=True)
        worker.start()
        _probe_until_listening(port)

        # When the browser delivers the real callback afterwards
        with urlopen(
            f"http://127.0.0.1:{port}/callback?code=the-code&state=the-state",
            timeout=5.0,
        ) as response:
            response.read()

        # Then the authorization code is returned
        worker.join(timeout=5.0)
        assert received["code"] == "the-code"

    def test_a_callback_carrying_a_foreign_state_aborts_the_wait(self) -> None:
        # Given a callback server awaiting a specific state
        when(webbrowser).open(...).thenReturn(True)
        port = _reserve_port()
        failure: dict[str, Optional[BaseException]] = {"error": None}

        def _await_callback() -> None:
            try:
                wait_for_authorization_code(
                    redirect_uri=f"http://127.0.0.1:{port}/callback",
                    state="the-state",
                    auth_url="http://example.com/auth",
                    timeout=5.0,
                )
            except AuthenticationError as auth_error:
                failure["error"] = auth_error

        worker = threading.Thread(target=_await_callback, daemon=True)
        worker.start()
        _probe_until_listening(port)

        # When a callback arrives bearing someone else's state
        with urlopen(
            f"http://127.0.0.1:{port}/callback?code=the-code&state=forged",
            timeout=5.0,
        ) as response:
            response.read()

        # Then the flow is rejected rather than accepting the code
        worker.join(timeout=5.0)
        assert "State mismatch" in str(failure["error"])

    def test_an_unrelated_get_before_the_callback_still_yields_the_code(self) -> None:
        # Given a callback server that has answered an unrelated GET
        when(webbrowser).open(...).thenReturn(True)
        port = _reserve_port()
        received: dict[str, Optional[str]] = {"code": None}

        def _await_callback() -> None:
            received["code"] = wait_for_authorization_code(
                redirect_uri=f"http://127.0.0.1:{port}/callback",
                state="the-state",
                auth_url="http://example.com/auth",
                timeout=5.0,
            )

        worker = threading.Thread(target=_await_callback, daemon=True)
        worker.start()
        _probe_until_listening(port)
        with suppress(HTTPError):
            urlopen(f"http://127.0.0.1:{port}/favicon.ico", timeout=5.0).close()

        # When the browser delivers the real callback afterwards
        with urlopen(
            f"http://127.0.0.1:{port}/callback?code=the-code&state=the-state",
            timeout=5.0,
        ) as response:
            response.read()

        # Then the authorization code is returned
        worker.join(timeout=5.0)
        assert received["code"] == "the-code"
