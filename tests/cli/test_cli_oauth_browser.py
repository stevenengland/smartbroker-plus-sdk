"""The loopback callback listener behind ``sbplus auth login``.

Every test is a real login: the CLI binds its listener, hands the authorize
URL to the fake browser, and the browser either calls back, pastes the
callback URL into the manual-entry prompt, or misbehaves on purpose. What
is asserted is what an operator sees — exit code and output — and what
reached the fake authorization server.
"""

from __future__ import annotations

import base64
import hashlib
import io
import socket
import sys
import threading
from typing import Optional, Union
from urllib.parse import urlparse

import pytest
from mockito import when

from smartbroker_plus_sdk import Environment, resolve_environment
from tests._fake_broker import (
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
    hold_port,
    require_free_port,
    reserve_port,
)
from tests._fake_clock import (
    FakeClock,
)
from tests._seeding import (
    CLIENT_ID,
    CLIENT_SECRET,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

_CONSENT_AND_DEFAULT_ALIAS = "y\n\n"
_PASTE_PROMPT = "paste the full callback URL"
_TIMED_OUT = "Authorization timed out"
_STALL_SECONDS = 30.0
_NOT_FOUND = 404
_OFFER_DELAY = 10.0
_DEFAULT_DEADLINE = 300.0
_JUST_SHORT = 0.5


def _login(
    sbplus: Sbplus,
    redirect_uri: Optional[str],
    *login_args: str,
    env: str = "sand",
    input: Union[str, io.IOBase] = _CONSENT_AND_DEFAULT_ALIAS,
    tty: bool = False,
) -> CliResult:
    """Run a first-time ``auth login --env <env>``, optionally on ``redirect_uri``."""
    redirect = ["--redirect-uri", redirect_uri] if redirect_uri else []
    return sbplus(
        *redirect,
        "--client-id",
        CLIENT_ID,
        "--client-secret",
        CLIENT_SECRET,
        "auth",
        "login",
        "--env",
        env,
        *login_args,
        input=input,
        tty=tty,
    )


def _exchanged_code(broker: FakeBroker) -> str:
    forms = broker.oauth.forms()
    assert len(forms) == 1, forms
    form = forms[0]
    assert form["grant_type"] == "authorization_code"
    return form["code"]


def _s256(verifier: str) -> str:
    """The RFC 7636 ``S256`` challenge for ``verifier``, computed independently."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _registered_port(environment: Environment) -> int:
    port = urlparse(resolve_environment(environment).default_redirect_uri).port
    assert port is not None
    return port


def _stall(*args: object) -> str:
    threading.Event().wait(_STALL_SECONDS)
    return "slow.example"


class TestLoopbackValidation:
    @pytest.mark.parametrize(
        "redirect_uri",
        [
            pytest.param("http://0.0.0.0:8765/callback", id="wildcard-address"),
            pytest.param("http://evil.example.com:8765/callback", id="public-host"),
        ],
    )
    def test_a_non_loopback_redirect_uri_is_refused_before_the_browser_opens(
        self, sbplus: Sbplus, broker: FakeBroker, redirect_uri: str
    ) -> None:
        # Given a redirect URI the listener cannot serve on loopback
        # When the login reaches the browser step
        result = _login(sbplus, redirect_uri)

        # Then it refuses without opening a browser or exchanging anything
        assert result.exit_code == 2
        assert "loopback" in result.output
        assert broker.oauth.token_requests == []

    def test_a_127_0_0_1_redirect_uri_is_served(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        result = _login(sbplus, browser.redirect_uri)

        assert result.exit_code == 0, result.output
        assert _exchanged_code(broker) == browser.code


class TestExchange:
    """The code is redeemed at the environment's issuer, bound to its verifier."""

    def test_the_code_is_exchanged_at_the_issuers_token_endpoint(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a sandbox login
        endpoints = resolve_environment(Environment.SAND)

        # When the browser delivers the callback
        result = _login(sbplus, browser.redirect_uri)

        # Then the authorize URL and the exchange both address the sandbox issuer
        assert result.exit_code == 0, result.output
        assert browser.opened[0].startswith(f"{endpoints.auth_url}/")
        exchanges = broker.oauth.token_requests
        assert len(exchanges) == 1, exchanges
        exchange = exchanges[0]
        assert str(exchange.url) == endpoints.token_url

    def test_the_exchange_proves_the_verifier_behind_the_advertised_challenge(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # When a login completes
        result = _login(sbplus, browser.redirect_uri)

        # Then the verifier it redeems with hashes to the challenge it advertised
        assert result.exit_code == 0, result.output
        advertised = browser.authorize_params()
        assert advertised["code_challenge_method"] == "S256"
        forms = broker.oauth.forms()
        assert len(forms) == 1, forms
        form = forms[0]
        assert _s256(form["code_verifier"]) == advertised["code_challenge"]

    def test_a_localhost_redirect_uri_is_served(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        redirect_uri = f"http://localhost:{reserve_port()}/callback"

        result = _login(sbplus, redirect_uri)

        assert result.exit_code == 0, result.output
        assert browser.authorize_params()["redirect_uri"] == redirect_uri
        assert _exchanged_code(broker) == browser.code


class TestStartup:
    def test_the_callback_port_listens_without_waiting_on_reverse_dns(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a host whose reverse DNS lookup stalls for longer than a test may run
        when(socket).getfqdn(...).thenAnswer(_stall)

        # When the login starts its listener
        result = _login(sbplus, browser.redirect_uri)

        # Then the browser's callback is answered regardless
        assert result.exit_code == 0, result.output
        assert _exchanged_code(broker) == browser.code


class TestManualCallbackEntry:
    """A browser that cannot reach the listener can still finish the login."""

    def test_pasting_the_callback_url_completes_the_login(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a listener the browser cannot reach
        pasted = browser.stdin(_CONSENT_AND_DEFAULT_ALIAS)

        # When the user pastes the callback URL at the --manual prompt
        result = _login(
            sbplus, browser.redirect_uri, "--manual", input=pasted, tty=True
        )

        # Then the login completes on the pasted code, exchanged under the
        # redirect URI the flow advertised
        assert result.exit_code == 0, result.output
        assert _PASTE_PROMPT in result.output
        assert browser.statuses == []
        assert _exchanged_code(broker) == browser.code
        assert broker.oauth.forms()[0]["redirect_uri"] == browser.redirect_uri

    def test_a_pasted_url_bearing_a_foreign_state_is_rejected(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a pasted URL from a different run
        browser.wrong_state("forged")
        pasted = browser.stdin(_CONSENT_AND_DEFAULT_ALIAS)

        # When it is pasted at the prompt
        result = _login(
            sbplus, browser.redirect_uri, "--manual", input=pasted, tty=True
        )

        # Then the login is refused and no code is exchanged
        assert result.exit_code == 2
        assert "State mismatch" in result.output
        assert broker.oauth.token_requests == []

    def test_a_pasted_url_carrying_an_error_surfaces_that_error(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given the authorization server sent the browser an error
        browser.error("access_denied")
        pasted = browser.stdin(_CONSENT_AND_DEFAULT_ALIAS)

        # When the URL is pasted at the prompt
        result = _login(
            sbplus, browser.redirect_uri, "--manual", input=pasted, tty=True
        )

        # Then that error is what the login reports
        assert result.exit_code == 2
        assert "access_denied" in result.output
        assert broker.oauth.token_requests == []

    def test_a_callback_arriving_during_the_prompt_still_wins(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a prompt that the user is still staring at
        unanswered = browser.stdin(
            _CONSENT_AND_DEFAULT_ALIAS, paste=False, prompt_first=True
        )

        # When the real callback arrives after all
        result = _login(
            sbplus, browser.redirect_uri, "--manual", input=unanswered, tty=True
        )

        # Then the delivered code wins over the unanswered prompt
        assert result.exit_code == 0, result.output
        assert _PASTE_PROMPT in result.output
        assert _exchanged_code(broker) == browser.code

    def test_manual_entry_is_withheld_from_a_run_without_a_terminal(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a run that asked for manual entry but may not prompt at all
        # When the callback arrives
        result = _login(sbplus, browser.redirect_uri, "--manual")

        # Then the paste prompt never appears
        assert result.exit_code == 0, result.output
        assert _PASTE_PROMPT not in result.output

    def test_an_interactive_run_does_not_offer_before_the_delay(
        self,
        sbplus: Sbplus,
        broker: FakeBroker,
        browser: FakeBrowser,
        clock: FakeClock,
    ) -> None:
        # Given an interactive run whose clock gets no closer to the offer
        # than just short of the delay
        clock.stop_at(_OFFER_DELAY - _JUST_SHORT)

        # When the callback arrives meanwhile
        result = _login(sbplus, browser.redirect_uri, tty=True)

        # Then the login completed without the offer having appeared
        assert result.exit_code == 0, result.output
        assert _PASTE_PROMPT not in result.output
        assert _exchanged_code(broker) == browser.code

    def test_an_interactive_run_offers_the_prompt_once_the_delay_has_passed(
        self,
        sbplus: Sbplus,
        broker: FakeBroker,
        browser: FakeBrowser,
        clock: FakeClock,
    ) -> None:
        # Given an interactive run whose browser cannot reach the listener,
        # and a user ready to paste the callback URL
        pasted = browser.stdin(_CONSENT_AND_DEFAULT_ALIAS)

        # When the login waits without --manual
        result = _login(sbplus, browser.redirect_uri, input=pasted, tty=True)

        # Then the prompt is offered after the delay and the pasted code wins
        assert result.exit_code == 0, result.output
        assert _PASTE_PROMPT in result.output
        assert clock.elapsed >= _OFFER_DELAY
        assert browser.statuses == []
        assert _exchanged_code(broker) == browser.code

    def test_a_run_without_a_terminal_is_never_offered_the_prompt(
        self,
        sbplus: Sbplus,
        broker: FakeBroker,
        browser: FakeBrowser,
        clock: FakeClock,
    ) -> None:
        # Given a run without a terminal whose callback never arrives
        browser.never_arrive(lambda: clock.advance(_DEFAULT_DEADLINE))

        # When the login waits until its deadline has passed
        result = _login(sbplus, browser.redirect_uri)

        # Then it gave up without ever offering the paste prompt
        assert result.exit_code == 2
        assert _TIMED_OUT in result.output
        assert _PASTE_PROMPT not in result.output
        assert broker.oauth.token_requests == []


class TestCallbackDeadline:
    def test_the_login_times_out_at_the_default_deadline(
        self,
        sbplus: Sbplus,
        broker: FakeBroker,
        browser: FakeBrowser,
        clock: FakeClock,
    ) -> None:
        # Given a callback that never arrives
        browser.never_arrive(
            lambda: clock.advance(_DEFAULT_DEADLINE - _JUST_SHORT),
            lambda: clock.advance(_JUST_SHORT),
        )

        # When the login waits just short of its deadline, then reaches it
        result = _login(sbplus, browser.redirect_uri)

        # Then it was still listening just short of the deadline, and gave up
        # at it as an authentication failure
        assert browser.statuses == [_NOT_FOUND, _NOT_FOUND, _NOT_FOUND, _NOT_FOUND]
        assert result.exit_code == 2
        assert _TIMED_OUT in result.flat
        assert broker.oauth.token_requests == []


class TestStrayRequests:
    def test_a_port_probe_before_the_callback_still_yields_the_code(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a port forwarder that probes the listener first
        browser.stray_first()

        # When the browser delivers the real callback afterwards
        result = _login(sbplus, browser.redirect_uri)

        # Then the authorization code is exchanged
        assert result.exit_code == 0, result.output
        assert _exchanged_code(broker) == browser.code

    def test_an_unrelated_get_before_the_callback_still_yields_the_code(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a listener that is asked for something else first
        browser.stray_first("/favicon.ico")

        # When the browser delivers the real callback afterwards
        result = _login(sbplus, browser.redirect_uri)

        # Then the stray GET is turned away and the code still exchanged
        assert result.exit_code == 0, result.output
        assert browser.statuses[0] == _NOT_FOUND
        assert _exchanged_code(broker) == browser.code

    def test_a_callback_carrying_a_foreign_state_aborts_the_wait(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a callback bearing someone else's state
        browser.wrong_state("forged")

        # When it arrives
        result = _login(sbplus, browser.redirect_uri)

        # Then the login is rejected rather than exchanging the code
        assert result.exit_code == 2
        assert "State mismatch" in result.output
        assert broker.oauth.token_requests == []

    def test_a_callback_reporting_an_error_aborts_the_wait(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        browser.error("access_denied")

        result = _login(sbplus, browser.redirect_uri)

        assert result.exit_code == 2
        assert "access_denied" in result.output
        assert broker.oauth.token_requests == []

    def test_a_callback_from_a_foreign_authority_aborts_before_any_exchange(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a flow that advertised one callback authority
        advertised = urlparse(browser.redirect_uri).netloc

        # When the browser is redirected through a different authority
        browser.forge_host("127.0.0.1:8766")
        result = _login(sbplus, browser.redirect_uri)

        # Then both authorities are named and the code is never exchanged
        assert result.exit_code == 2
        message = result.flat
        assert advertised in message
        assert "127.0.0.1:8766" in message
        assert "--redirect-uri" in message
        assert broker.oauth.token_requests == []


class TestListenerFollowsTheRedirectUri:
    """The listener's address comes from the redirect URI it will be sent."""

    @pytest.mark.parametrize(
        "environment", [Environment.PROD, Environment.SAND], ids=["prod", "sand"]
    )
    def test_the_registered_redirect_uri_is_served_on_its_own_port(
        self,
        sbplus: Sbplus,
        broker: FakeBroker,
        browser: FakeBrowser,
        environment: Environment,
    ) -> None:
        # Given the redirect URI the environment has registered, on a free port
        registered = resolve_environment(environment).default_redirect_uri
        require_free_port(_registered_port(environment))

        # When a login states no redirect URI of its own
        result = _login(sbplus, None, env=environment.value)

        # Then that URI is advertised, served, and sent with the exchange
        assert result.exit_code == 0, result.output
        assert browser.authorize_params()["redirect_uri"] == registered
        forms = broker.oauth.forms()
        assert len(forms) == 1, forms
        form = forms[0]
        assert form["redirect_uri"] == registered

    @pytest.mark.parametrize(
        "environment", [Environment.PROD, Environment.SAND], ids=["prod", "sand"]
    )
    def test_a_login_stating_no_redirect_uri_needs_the_registered_port(
        self,
        sbplus: Sbplus,
        broker: FakeBroker,
        browser: FakeBrowser,
        environment: Environment,
    ) -> None:
        """Holds on any machine: the port is taken on purpose, never needed free."""
        # Given the environment's registered port is taken
        with hold_port(_registered_port(environment)):
            # When a login states no redirect URI of its own
            result = _login(sbplus, None, env=environment.value)

        # Then it fails to listen there, before any browser opens
        assert result.exit_code == 1, result.output
        assert browser.opened == []
        assert broker.oauth.token_requests == []

    def test_a_held_callback_port_is_named_with_the_override_that_frees_it(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given the redirect URI's port is held by another listener
        port = urlparse(browser.redirect_uri).port
        assert port is not None
        with hold_port(port):
            # When a login tries to listen there
            result = _login(sbplus, browser.redirect_uri)

        # Then it fails before the browser opens, saying which port, which
        # redirect URI, and how to point the login elsewhere
        assert result.exit_code == 1, result.output
        assert browser.opened == []
        assert broker.oauth.token_requests == []
        message = result.flat_stderr
        assert f"port {port}" in message
        assert browser.redirect_uri in message
        assert "--redirect-uri" in message
        assert "SMARTBROKER_REDIRECT_URI" in message
        assert "Errno" not in message

    def test_a_port_held_without_exclusive_use_is_still_refused(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        """An ordinary listener holds the port, not one that demands exclusivity.

        On Windows a listener that set ``SO_REUSEADDR`` would let a second
        such socket bind the same port, so callbacks could land on either.
        """
        # Given the redirect URI's port is held the way an HTTPServer holds it
        port = urlparse(browser.redirect_uri).port
        assert port is not None
        with hold_port(port, exclusive=False):
            # When a login tries to listen there
            result = _login(sbplus, browser.redirect_uri)

        # Then it fails before the browser opens, naming the port
        assert result.exit_code == 1, result.output
        assert browser.opened == []
        assert broker.oauth.token_requests == []
        assert f"port {port}" in result.flat_stderr

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="Windows may refuse a port held exclusively as access denied",
    )
    def test_a_held_callback_port_is_advised_to_be_freed(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given the redirect URI's port is held by another listener
        port = urlparse(browser.redirect_uri).port
        assert port is not None
        with hold_port(port):
            # When a login tries to listen there
            result = _login(sbplus, browser.redirect_uri)

        # Then the message advises freeing the port
        assert result.exit_code == 1, result.output
        assert "free it" in result.flat_stderr

    def test_a_port_that_cannot_be_listened_on_is_not_called_held(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        """The callback listener is IPv4-only, so an IPv6 loopback never binds."""
        # Given a loopback redirect URI the listener cannot bind, though no
        # one holds its port
        port = urlparse(browser.redirect_uri).port
        redirect_uri = f"http://[::1]:{port}/callback"

        # When a login tries to listen there
        result = _login(sbplus, redirect_uri)

        # Then it fails before the browser opens, naming the port, the
        # redirect URI and the override, without advising to free the port
        assert result.exit_code == 1, result.output
        assert browser.opened == []
        assert broker.oauth.token_requests == []
        message = result.flat_stderr
        assert f"port {port}" in message
        assert redirect_uri in message
        assert "--redirect-uri" in message
        assert "SMARTBROKER_REDIRECT_URI" in message
        assert "free it" not in message

    def test_a_redirect_uri_naming_no_port_is_refused(
        self, sbplus: Sbplus, broker: FakeBroker
    ) -> None:
        # Given a loopback redirect URI that states no port
        # When the login tries to serve it
        result = _login(sbplus, "http://127.0.0.1/callback")

        # Then it refuses rather than substituting a port of its own
        assert result.exit_code == 2
        assert "no port" in result.output
        assert broker.oauth.token_requests == []


class TestProductionCallbackPath:
    def test_a_callback_on_the_production_path_yields_the_code(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a flow whose redirect URI names production's callback path
        redirect_uri = f"http://127.0.0.1:{reserve_port()}/reachme"

        # When the browser delivers the callback to that path
        result = _login(sbplus, redirect_uri)

        # Then the authorization code is exchanged
        assert result.exit_code == 0, result.output
        assert _exchanged_code(broker) == browser.code
