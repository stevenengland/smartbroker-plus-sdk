"""Tests for the OAuth browser callback server."""

import socket
import threading
import time
import webbrowser
from contextlib import suppress
from http.client import HTTPConnection
from typing import Optional
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest
import typer
from mockito import ANY, mock, verify, when

import smartbroker_plus_sdk._cli._oauth_browser as browser_mod
from smartbroker_plus_sdk._cli._oauth_browser import wait_for_authorization_code
from smartbroker_plus_sdk import AuthenticationError
from smartbroker_plus_sdk import Environment, resolve_environment

_SHORT_DELAY = 0.4


def _stall(*args: object) -> str:
    time.sleep(30)
    return "slow.example"


def _stall_prompt(*args: object, **kwargs: object) -> str:
    """Stand in for a user who never answers the manual-entry prompt."""
    time.sleep(30)
    return ""


def _reserve_port() -> int:
    with socket.socket() as probe_socket:
        probe_socket.bind(("127.0.0.1", 0))
        return int(probe_socket.getsockname()[1])


def _get_with_host(port: int, path: str, host_header: str) -> None:
    """GET *path* on the loopback callback port under a forged Host header."""
    connection = HTTPConnection("127.0.0.1", port, timeout=5.0)
    try:
        connection.putrequest("GET", path, skip_host=True)
        connection.putheader("Host", host_header)
        connection.endheaders()
        connection.getresponse().read()
    finally:
        connection.close()


def _probe_until_listening(port: int, deadline: float = 5.0) -> None:
    give_up_at = time.monotonic() + deadline
    while time.monotonic() < give_up_at:
        with socket.socket() as probe_socket:
            if probe_socket.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.01)
    raise AssertionError(f"callback server never listened on {port}")


class TestCallbackWait:
    def test_the_default_wait_covers_the_login_approval_ticket(self) -> None:
        # Given a login that types credentials and then approves in the app
        when(webbrowser).open(...).thenReturn(True)
        when(browser_mod).monotonic().thenReturn(1000.0)
        when(browser_mod)._serve_until_resolved(...).thenReturn(None)
        port = _reserve_port()

        # When the browser flow starts without an explicit timeout
        with pytest.raises(AuthenticationError):
            wait_for_authorization_code(
                redirect_uri=f"http://127.0.0.1:{port}/callback",
                state="the-state",
                auth_url="http://example.com/auth",
            )

        # Then the callback deadline lies 300 seconds out
        verify(browser_mod)._serve_until_resolved(ANY, ANY, 1300.0)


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


class TestManualCallbackEntry:
    """A browser that cannot reach the listener can still finish the login."""

    def test_pasting_the_callback_url_completes_the_login(self) -> None:
        # Given a listener the browser cannot reach
        when(webbrowser).open(...).thenReturn(True)
        port = _reserve_port()
        when(typer).prompt(...).thenReturn(
            "http://127.0.0.1:9999/callback?code=pasted-code&state=the-state"
        )

        # When the user pastes the callback URL
        code = wait_for_authorization_code(
            redirect_uri=f"http://127.0.0.1:{port}/callback",
            state="the-state",
            auth_url="http://example.com/auth",
            timeout=5.0,
            manual=True,
            interactive=True,
        )

        # Then the login completes on the pasted code
        assert code == "pasted-code"

    def test_a_pasted_url_bearing_a_foreign_state_is_rejected(self) -> None:
        # Given a pasted URL from a different run
        when(webbrowser).open(...).thenReturn(True)
        port = _reserve_port()
        when(typer).prompt(...).thenReturn(
            "http://127.0.0.1:8765/callback?code=pasted-code&state=forged"
        )

        # When it is pasted at the prompt
        with pytest.raises(AuthenticationError, match="State mismatch"):
            wait_for_authorization_code(
                redirect_uri=f"http://127.0.0.1:{port}/callback",
                state="the-state",
                auth_url="http://example.com/auth",
                timeout=5.0,
                manual=True,
                interactive=True,
            )

    def test_a_pasted_url_carrying_an_error_surfaces_that_error(self) -> None:
        # Given the authorization server sent the browser an error
        when(webbrowser).open(...).thenReturn(True)
        port = _reserve_port()
        when(typer).prompt(...).thenReturn(
            "http://127.0.0.1:8765/callback?error=access_denied&state=the-state"
        )

        # When the URL is pasted at the prompt
        with pytest.raises(AuthenticationError, match="access_denied"):
            wait_for_authorization_code(
                redirect_uri=f"http://127.0.0.1:{port}/callback",
                state="the-state",
                auth_url="http://example.com/auth",
                timeout=5.0,
                manual=True,
                interactive=True,
            )

    def test_a_callback_arriving_during_the_prompt_still_wins(self) -> None:
        # Given a prompt that the user is still staring at
        when(webbrowser).open(...).thenReturn(True)
        port = _reserve_port()
        when(typer).prompt(...).thenAnswer(_stall_prompt)
        received: dict[str, Optional[str]] = {"code": None}

        def _await_callback() -> None:
            received["code"] = wait_for_authorization_code(
                redirect_uri=f"http://127.0.0.1:{port}/callback",
                state="the-state",
                auth_url="http://example.com/auth",
                timeout=5.0,
                manual=True,
                interactive=True,
            )

        worker = threading.Thread(target=_await_callback, daemon=True)
        worker.start()
        _probe_until_listening(port)

        # When the real callback arrives after all
        with urlopen(
            f"http://127.0.0.1:{port}/callback?code=delivered-code&state=the-state",
            timeout=5.0,
        ) as response:
            response.read()

        # Then the delivered code wins over the unanswered prompt
        worker.join(timeout=5.0)
        assert received["code"] == "delivered-code"

    def test_a_non_interactive_run_is_never_prompted(self) -> None:
        # Given a run with no terminal to prompt at
        when(webbrowser).open(...).thenReturn(True)
        when(typer).prompt(...).thenReturn("")
        port = _reserve_port()

        # When the callback never arrives
        with pytest.raises(AuthenticationError, match="timed out"):
            wait_for_authorization_code(
                redirect_uri=f"http://127.0.0.1:{port}/callback",
                state="the-state",
                auth_url="http://example.com/auth",
                timeout=0.5,
            )

        # Then today's timeout behaviour stands, unprompted
        verify(typer, times=0).prompt(...)

    def test_manual_entry_is_withheld_from_a_non_interactive_run(self) -> None:
        # Given a run that asked for manual entry but may not prompt at all
        when(webbrowser).open(...).thenReturn(True)
        when(typer).prompt(...).thenReturn("")
        port = _reserve_port()

        # When the callback never arrives
        with pytest.raises(AuthenticationError, match="timed out"):
            wait_for_authorization_code(
                redirect_uri=f"http://127.0.0.1:{port}/callback",
                state="the-state",
                auth_url="http://example.com/auth",
                timeout=0.5,
                manual=True,
                interactive=False,
            )

        # Then today's timeout behaviour stands, unprompted
        verify(typer, times=0).prompt(...)

    def test_the_offer_follows_the_browser_by_the_delay(self) -> None:
        """The offer is scheduled, lands after the browser, and waits out the delay.

        The shipped delay is longer than the suite's per-test timeout, so
        the run is given a shorter one to observe the ordering; that the
        default is long in the first place is held from below by
        ``test_an_interactive_run_does_not_offer_before_the_delay``.
        """
        # Given an interactive run given a short offer delay
        timeline: list[tuple[str, float]] = []
        opened_at = time.monotonic()

        def _record_open(_: str) -> bool:
            timeline.append(("browser", time.monotonic() - opened_at))
            return True

        def _record_prompt(*args: object, **kwargs: object) -> str:
            timeline.append(("offer", time.monotonic() - opened_at))
            time.sleep(30)
            return ""

        when(webbrowser).open(...).thenAnswer(_record_open)
        when(typer).prompt(...).thenAnswer(_record_prompt)
        port = _reserve_port()

        # When the callback never arrives
        with pytest.raises(AuthenticationError, match="timed out"):
            wait_for_authorization_code(
                redirect_uri=f"http://127.0.0.1:{port}/callback",
                state="the-state",
                auth_url="http://example.com/auth",
                timeout=_SHORT_DELAY * 4,
                interactive=True,
                offer_delay=_SHORT_DELAY,
            )

        # Then the browser opened first and the offer followed a delay later
        assert [moment for moment, _ in timeline] == ["browser", "offer"]
        assert timeline[1][1] - timeline[0][1] >= _SHORT_DELAY

    def test_an_interactive_run_does_not_offer_before_the_delay(self) -> None:
        # Given an interactive run whose deadline falls inside the offer delay
        when(webbrowser).open(...).thenReturn(True)
        when(typer).prompt(...).thenReturn("")
        port = _reserve_port()

        # When the callback never arrives
        with pytest.raises(AuthenticationError, match="timed out"):
            wait_for_authorization_code(
                redirect_uri=f"http://127.0.0.1:{port}/callback",
                state="the-state",
                auth_url="http://example.com/auth",
                timeout=0.5,
                interactive=True,
            )

        # Then the offer has not appeared yet
        verify(typer, times=0).prompt(...)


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

    def test_a_callback_from_a_foreign_authority_aborts_before_any_exchange(
        self,
    ) -> None:
        # Given a flow that advertised one callback authority
        when(webbrowser).open(...).thenReturn(True)
        port = _reserve_port()
        advertised = f"127.0.0.1:{port}"
        failure: dict[str, Optional[BaseException]] = {"error": None}

        def _await_callback() -> None:
            try:
                wait_for_authorization_code(
                    redirect_uri=f"http://{advertised}/callback",
                    state="the-state",
                    auth_url="http://example.com/auth",
                    timeout=5.0,
                )
            except AuthenticationError as auth_error:
                failure["error"] = auth_error

        worker = threading.Thread(target=_await_callback, daemon=True)
        worker.start()
        _probe_until_listening(port)

        # When the browser is redirected through a different authority
        _get_with_host(
            port, "/callback?code=the-code&state=the-state", "127.0.0.1:8766"
        )

        # Then both authorities are named and the code is never returned
        worker.join(timeout=5.0)
        message = str(failure["error"])
        assert advertised in message
        assert "127.0.0.1:8766" in message
        assert "--redirect-uri" in message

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


class TestListenerFollowsTheRedirectUri:
    """The listener's address comes from the redirect URI it will be sent."""

    def _address_bound_for(self, redirect_uri: str) -> tuple[str, int]:
        captured: list[tuple[str, int]] = []

        def capture(address: tuple[str, int], handler: object) -> object:
            captured.append(address)
            return mock()

        when(webbrowser).open(...).thenReturn(True)
        when(browser_mod).OAuthCallbackServer(..., ...).thenAnswer(capture)
        with pytest.raises(AuthenticationError, match="timed out"):
            wait_for_authorization_code(
                redirect_uri=redirect_uri,
                state="some-state",
                auth_url="http://example.com/auth",
                timeout=0.1,
            )
        return captured[0]

    def test_the_production_redirect_uri_is_served_on_its_own_port(self) -> None:
        # Given the redirect URI production has registered
        redirect_uri = resolve_environment(Environment.PROD).default_redirect_uri

        # When the browser flow starts the listener
        host, port = self._address_bound_for(redirect_uri)

        # Then it binds the port that URI names
        assert (host, port) == ("127.0.0.1", 9442)

    def test_the_sandbox_redirect_uri_is_served_on_its_own_port(self) -> None:
        # Given the redirect URI the sandbox has registered
        redirect_uri = resolve_environment(Environment.SAND).default_redirect_uri

        # When the browser flow starts the listener
        host, port = self._address_bound_for(redirect_uri)

        # Then it binds the port that URI names
        assert (host, port) == ("127.0.0.1", 8765)

    def test_a_redirect_uri_naming_no_port_is_refused(self) -> None:
        # Given a loopback redirect URI that states no port
        # When the browser flow tries to serve it
        # Then it refuses rather than substituting a port of its own
        with pytest.raises(AuthenticationError, match="no port"):
            wait_for_authorization_code(
                redirect_uri="http://127.0.0.1/callback",
                state="some-state",
                auth_url="http://example.com/auth",
            )


class TestProductionCallbackPath:
    def test_a_callback_on_the_production_path_yields_the_code(self) -> None:
        # Given a flow whose redirect URI names production's callback path
        when(webbrowser).open(...).thenReturn(True)
        port = _reserve_port()
        received: dict[str, Optional[str]] = {"code": None}

        def _await_callback() -> None:
            received["code"] = wait_for_authorization_code(
                redirect_uri=f"http://127.0.0.1:{port}/reachme",
                state="the-state",
                auth_url="http://example.com/auth",
                timeout=5.0,
            )

        worker = threading.Thread(target=_await_callback, daemon=True)
        worker.start()
        _probe_until_listening(port)

        # When the browser delivers the callback to that path
        with urlopen(
            f"http://127.0.0.1:{port}/reachme?code=the-code&state=the-state",
            timeout=5.0,
        ) as response:
            response.read()

        # Then the authorization code is returned
        worker.join(timeout=5.0)
        assert received["code"] == "the-code"
