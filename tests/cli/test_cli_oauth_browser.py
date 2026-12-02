"""Where the loopback callback listener behind ``sbplus auth login`` listens.

Every test is a real login: the CLI binds its listener, hands the authorize
URL to the fake browser, and the browser calls back. What is asserted is
what an operator sees — exit code and output — and what reached the fake
authorization server.
"""

from __future__ import annotations

import base64
import hashlib
import socket
import sys
import threading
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
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._oauth_browser_support import (
    exchanged_code,
    login,
)

_STALL_SECONDS = 30.0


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
        result = login(sbplus, redirect_uri)

        # Then it refuses without opening a browser or exchanging anything
        assert result.exit_code == 2
        assert "loopback" in result.output
        assert broker.oauth.token_requests == []

    def test_a_127_0_0_1_redirect_uri_is_served(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        result = login(sbplus, browser.redirect_uri)

        assert result.exit_code == 0, result.output
        assert exchanged_code(broker) == browser.code


class TestExchange:
    """The code is redeemed at the environment's issuer, bound to its verifier."""

    def test_the_code_is_exchanged_at_the_issuers_token_endpoint(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a sandbox login
        endpoints = resolve_environment(Environment.SAND)

        # When the browser delivers the callback
        result = login(sbplus, browser.redirect_uri)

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
        result = login(sbplus, browser.redirect_uri)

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

        result = login(sbplus, redirect_uri)

        assert result.exit_code == 0, result.output
        assert browser.authorize_params()["redirect_uri"] == redirect_uri
        assert exchanged_code(broker) == browser.code


class TestStartup:
    def test_the_callback_port_listens_without_waiting_on_reverse_dns(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a host whose reverse DNS lookup stalls for longer than a test may run
        when(socket).getfqdn(...).thenAnswer(_stall)

        # When the login starts its listener
        result = login(sbplus, browser.redirect_uri)

        # Then the browser's callback is answered regardless
        assert result.exit_code == 0, result.output
        assert exchanged_code(broker) == browser.code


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
        result = login(sbplus, None, env=environment.value)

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
            result = login(sbplus, None, env=environment.value)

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
            result = login(sbplus, browser.redirect_uri)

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
            result = login(sbplus, browser.redirect_uri)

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
            result = login(sbplus, browser.redirect_uri)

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
        result = login(sbplus, redirect_uri)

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
        result = login(sbplus, "http://127.0.0.1/callback")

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
        result = login(sbplus, redirect_uri)

        # Then the authorization code is exchanged
        assert result.exit_code == 0, result.output
        assert exchanged_code(broker) == browser.code
