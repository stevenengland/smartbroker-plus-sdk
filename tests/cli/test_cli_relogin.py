"""Automatic re-login: an ended session on a terminal logs in again, then retries.

The session ends on the wire, with a refused refresh grant; the fake browser
completes the login, and the retry is read back from the requests it sends,
the row it leaves and what ``sbplus`` printed.
"""

from __future__ import annotations

import base64
import errno
import hashlib
import tempfile
from urllib.parse import urlparse

import pytest
from mockito import when

from smartbroker_plus_sdk import FileTokenCache
from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
    require_free_port,
)
from tests._seeding import (
    SeededCredential,
    Seeder,
)
from tests._token_state import (
    EXPIRED,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._interactive_run import (
    run_interactive,
)

_PORTFOLIOS_PATH = f"{B2B}/portfolios"
_LIST = ("portfolios", "list")
_SAND_AUTH_HOST = "auth.sand.paas.winning.wocio.de"
_CUSTOM_AUTH_BASE = "https://sso.example.test/realms/custom"
_CUSTOM_API = "https://api.example.test"
_PROD_AUTH_BASE = "https://secure.smartbrokerplus.de/realms/smartbroker"
_PROD_LOOPBACK = "http://127.0.0.1:9442/reachme"
_CUSTOM_LOOPBACK = "http://127.0.0.1:8765/callback"
_READ_ONLY = OSError(errno.EROFS, "Read-only file system")


def _require_registered_loopback(redirect_uri: str) -> None:
    """Fail under CI, skip elsewhere, unless the registered port can be bound."""
    port = urlparse(redirect_uri).port
    assert port is not None
    require_free_port(port)


def _s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _end_session(
    seed: Seeder, broker: FakeBroker, description: str = "Token is not active"
) -> SeededCredential:
    credential = seed.credential(token=EXPIRED)
    broker.oauth.reject_refresh(description)
    return credential


class TestAutomaticRelogin:
    """An ended session on an interactive terminal logs in again, then retries."""

    def test_the_browser_login_completes_and_the_command_is_retried(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        credential = _end_session(seed, broker)
        listed = broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = run_interactive(sbplus, "--redirect-uri", browser.redirect_uri, *_LIST)

        assert result.exit_code == 0, result.output
        assert "Session expired — re-authenticating..." in result.stderr
        assert listed.hits == 1
        assert listed.requests[0].headers["Authorization"] == (
            f"Bearer {broker.oauth.latest.access_token}"
        )
        stored = seed.token(credential)
        assert stored is not None
        assert stored.access_token == broker.oauth.latest.access_token

    def test_the_browser_is_sent_to_the_credentials_authorization_server(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        _end_session(seed, broker)
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        run_interactive(sbplus, "--redirect-uri", browser.redirect_uri, *_LIST)

        opened = urlparse(browser.opened[0])
        params = browser.authorize_params()
        assert opened.hostname == _SAND_AUTH_HOST
        assert params["client_id"] == "test-client"
        assert params["redirect_uri"] == browser.redirect_uri
        assert params["code_challenge_method"] == "S256"

    def test_the_browser_goes_to_the_issuer_the_token_row_binds(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a custom-server login whose preferences row still names sand
        credential = seed.custom_server(
            "https://auth.example.com/realms/myapp",
            base_url="http://api.example.com",
            token=EXPIRED,
        )
        seed.prefs_row(credential.key, "sand", None, "sand")
        broker.oauth.reject_refresh()
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        # When the ended session is logged in to again
        result = run_interactive(sbplus, "--redirect-uri", browser.redirect_uri, *_LIST)

        # Then the browser and the rewritten row both name the bound issuer
        assert result.exit_code == 0, result.output
        assert urlparse(browser.opened[0]).hostname == "auth.example.com"
        stored = seed.token(credential)
        assert stored is not None
        assert stored.access_token == broker.oauth.latest.access_token
        assert stored.issuer == "https://auth.example.com/realms/myapp"

    def test_the_code_is_exchanged_with_the_advertised_verifier(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        _end_session(seed, broker)
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        run_interactive(sbplus, "--redirect-uri", browser.redirect_uri, *_LIST)

        exchange = broker.oauth.forms()[-1]
        assert exchange["grant_type"] == "authorization_code"
        assert exchange["code"] == browser.code
        assert exchange["redirect_uri"] == browser.redirect_uri
        assert _s256(exchange["code_verifier"]) == (
            browser.authorize_params()["code_challenge"]
        )

    def test_without_an_explicit_redirect_uri_the_environments_own_is_used(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        _require_registered_loopback(_PROD_LOOPBACK)
        seed.credential("prod", token=EXPIRED)
        broker.oauth.reject_refresh()
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = run_interactive(sbplus, *_LIST)

        assert result.exit_code == 0, result.output
        assert browser.authorize_params()["redirect_uri"] == _PROD_LOOPBACK

    def test_a_custom_server_credential_logs_in_again_there_on_its_loopback(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        _require_registered_loopback(_CUSTOM_LOOPBACK)
        seed.custom_server(_CUSTOM_AUTH_BASE, base_url=_CUSTOM_API, token=EXPIRED)
        broker.oauth.reject_refresh()
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = run_interactive(sbplus, *_LIST)

        assert result.exit_code == 0, result.output
        assert browser.opened[0].startswith(_CUSTOM_AUTH_BASE)
        assert browser.authorize_params()["redirect_uri"] == _CUSTOM_LOOPBACK

    def test_a_matching_selector_does_not_move_the_login_loopback(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        _require_registered_loopback(_PROD_LOOPBACK)
        seed.credential("prod", token=EXPIRED)
        broker.oauth.reject_refresh()
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = run_interactive(
            sbplus, "--env", "prod", "--auth-base-url", _PROD_AUTH_BASE, *_LIST
        )

        assert result.exit_code == 0, result.output
        assert browser.opened[0].startswith(_PROD_AUTH_BASE)
        assert browser.authorize_params()["redirect_uri"] == _PROD_LOOPBACK

    def test_a_conflicting_selector_ends_before_a_token_request_or_browser(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        """An ended session on a terminal never reaches re-login past the refusal.

        The client factory refuses the selector first, so neither the refresh
        that would fail nor the browser login after it is ever attempted.
        """
        _end_session(seed, broker)

        result = run_interactive(sbplus, "--env", "prod", *_LIST)

        assert result.exit_code == 2
        assert "re-authenticating" not in result.stderr
        assert broker.requests == []

    def test_a_session_still_ended_after_relogin_exits_eleven_without_usage(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Regression for old#435: the retry must resolve the credential's own
        # environment instead of falling through to a usage error.
        _end_session(seed, broker, "Session not active")
        broker.oauth.expires_in = 0
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = run_interactive(sbplus, "--redirect-uri", browser.redirect_uri, *_LIST)

        assert result.exit_code == 11
        assert "Session Expired:" in result.stderr
        assert "Usage:" not in result.output
        assert "No authorization server is stored" not in result.output

    def test_a_retry_that_fails_leaves_the_next_command_to_resolve_afresh(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        _end_session(seed, broker, "Session not active")
        broker.oauth.expires_in = 0
        listed = broker.on("GET", _PORTFOLIOS_PATH, json=[])

        retried = run_interactive(
            sbplus, "--redirect-uri", browser.redirect_uri, *_LIST
        )
        other = seed.credential(client_id="other-client", alias="other")
        following = sbplus(*_LIST)

        assert retried.exit_code == 11
        assert following.exit_code == 0, following.output
        assert [request.headers["Authorization"] for request in listed.requests] == [
            f"Bearer {other.access_token}"
        ]
        assert len(browser.opened) == 1

    def test_a_command_without_a_session_of_its_own_exits_eleven(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # 'auth refresh' builds no command session, so there is nothing to
        # log in again for: no browser opens (the fixture would refuse it),
        # and the command is not run a second time without a re-login.
        _end_session(seed, broker)

        result = run_interactive(sbplus, "auth", "refresh")

        refreshes = [
            form
            for form in broker.oauth.forms()
            if form["grant_type"] == "refresh_token"
        ]
        assert result.exit_code == 11
        assert "re-authenticating" not in result.stderr
        assert (
            "Run 'sbplus auth logout sand', then 'sbplus auth login --env sand'"
            " to start a new one."
        ) in result.flat_stderr
        assert len(refreshes) == 1


class TestRetryKeepsTheReauthenticatedCredential:
    """The retry after a re-login acts only as the credential just logged in again.

    The browser stays open long enough for another terminal to act; the
    tests make that happen just before the callback arrives.
    """

    def test_a_switched_active_credential_waits_for_the_next_command(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        relogged = _end_session(seed, broker)
        other = seed.credential(client_id="other-client", alias="other", active=False)
        browser.before_callback(lambda: seed.activate(other))
        listed = broker.on("GET", _PORTFOLIOS_PATH, json=[])

        retried = run_interactive(
            sbplus, "--redirect-uri", browser.redirect_uri, *_LIST
        )
        following = sbplus(*_LIST)

        assert retried.exit_code == 0, retried.output
        assert following.exit_code == 0, following.output
        assert [request.headers["Authorization"] for request in listed.requests] == [
            f"Bearer {broker.oauth.latest.access_token}",
            f"Bearer {other.access_token}",
        ]
        stored = seed.token(relogged)
        assert stored is not None
        assert stored.access_token == broker.oauth.latest.access_token

    def test_a_concurrent_login_under_the_same_key_is_neither_used_nor_overwritten(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        relogged = _end_session(seed, broker)

        def log_in_elsewhere() -> None:
            seed.credential(access_token="access-concurrent")

        browser.before_callback(log_in_elsewhere)
        listed = broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = run_interactive(sbplus, "--redirect-uri", browser.redirect_uri, *_LIST)

        assert result.exit_code == 0, result.output
        assert listed.requests[0].headers["Authorization"] == (
            f"Bearer {broker.oauth.latest.access_token}"
        )
        stored = seed.token(relogged)
        assert stored is not None
        assert stored.access_token == "access-concurrent"

    def test_a_logout_meanwhile_stops_the_command_before_its_retry(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        relogged = _end_session(seed, broker)

        def log_out_elsewhere() -> None:
            FileTokenCache(seed.cache_dir).delete(relogged.key)

        browser.before_callback(log_out_elsewhere)
        listed = broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = run_interactive(sbplus, "--redirect-uri", browser.redirect_uri, *_LIST)

        assert result.exit_code == 2, result.output
        assert (
            "was logged out meanwhile, so nothing was saved."
            " Run 'sbplus auth login --env sand' to log in again."
        ) in result.flat_stderr
        assert listed.requests == []
        assert seed.token(relogged) is None

    def test_a_relogin_that_cannot_write_the_cache_fails_before_its_retry(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        relogged = _end_session(seed, broker)

        def make_the_cache_read_only() -> None:
            when(tempfile).mkstemp(...).thenRaise(_READ_ONLY)

        browser.before_callback(make_the_cache_read_only)
        listed = broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = run_interactive(sbplus, "--redirect-uri", browser.redirect_uri, *_LIST)

        assert result.exit_code == 1, result.output
        assert "Error: [Errno 30] Read-only file system" in result.stderr
        assert listed.requests == []
        stored = seed.token(relogged)
        assert stored is not None
        assert stored.access_token == relogged.access_token


class TestRefusedCodeRendering:
    """A code refused during re-login is reported as such, in the server's words."""

    @pytest.mark.parametrize(
        "description",
        [
            "Incorrect redirect_uri",
            "Incorrect redirect_uri [expected /callback]",
            "redirect_uri [/callback",
        ],
        ids=["plain", "bracketed", "unbalanced"],
    )
    def test_the_refusal_is_named_with_the_servers_pair(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        description: str,
    ) -> None:
        _end_session(seed, broker)
        broker.oauth.reject_code(description)

        result = run_interactive(sbplus, "--redirect-uri", browser.redirect_uri, *_LIST)

        stderr = result.flat_stderr
        assert result.exit_code == 2
        assert (
            "Authorization Code Rejected: The authorization server refused the"
            " authorization code, so the login did not complete."
            f" (invalid_grant: {description})"
        ) in stderr
        assert "session has ended" not in stderr
