"""What reaches the loopback callback listener besides the genuine callback.

Probes, stray requests, forged callbacks, resets and silent connections
must neither end nor stall the wait; only a callback carrying the run's
state answers the login, and the deadline holds regardless.
"""

from __future__ import annotations

import socket
from typing import Callable
from urllib.parse import urlparse

import pytest
from mockito import when

from tests._fake_broker import (
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
)
from tests._fake_clock import (
    FakeClock,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._oauth_browser_support import (
    DEFAULT_DEADLINE,
    JUST_SHORT,
    PAGE_CHOSEN,
    REPEATS,
    TIMED_OUT,
    exchanged_code,
    login,
)

_NOT_FOUND = 404
_BAD_REQUEST = 400
_IGNORED_NOTICE = "does not carry this login's state"
_FLOOD = 20
_RESETS = 3
_LAST_SECOND = 1.0
_IGNORED_PAGE = "does not belong to the login in progress and was ignored"


def _page_chosen_error(state: str) -> str:
    """A forged callback query: an error of the page's choosing, no state."""
    return f"error={PAGE_CHOSEN}"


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
            lambda: clock.advance(DEFAULT_DEADLINE - JUST_SHORT),
            lambda: clock.advance(JUST_SHORT),
        )

        # When the login waits just short of its deadline, then reaches it
        result = login(sbplus, browser.redirect_uri)

        # Then it was still listening just short of the deadline, and gave up
        # at it as an authentication failure
        assert browser.statuses == [_NOT_FOUND, _NOT_FOUND, _NOT_FOUND, _NOT_FOUND]
        assert result.exit_code == 2
        assert TIMED_OUT in result.flat
        assert broker.oauth.token_requests == []


class TestStrayRequests:
    def test_a_port_probe_before_the_callback_still_yields_the_code(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a port forwarder that probes the listener first
        browser.stray_first()

        # When the browser delivers the real callback afterwards
        result = login(sbplus, browser.redirect_uri)

        # Then the authorization code is exchanged
        assert result.exit_code == 0, result.output
        assert exchanged_code(broker) == browser.code

    def test_an_unrelated_get_before_the_callback_still_yields_the_code(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a listener that is asked for something else first
        browser.stray_first("/favicon.ico")

        # When the browser delivers the real callback afterwards
        result = login(sbplus, browser.redirect_uri)

        # Then the stray GET is turned away and the code still exchanged
        assert result.exit_code == 0, result.output
        assert browser.statuses[0] == _NOT_FOUND
        assert exchanged_code(broker) == browser.code

    def test_a_callback_reporting_an_error_aborts_the_wait(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        browser.error("access_denied")

        result = login(sbplus, browser.redirect_uri)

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
        result = login(sbplus, browser.redirect_uri)

        # Then both authorities are named and the code is never exchanged
        assert result.exit_code == 2
        message = result.flat
        assert advertised in message
        assert "127.0.0.1:8766" in message
        assert "--redirect-uri" in message
        assert broker.oauth.token_requests == []


class TestCallbacksThatDoNotAnswerTheLogin:
    """Only a callback carrying the run's state can end the wait.

    Any page open in the operator's browser can request the loopback
    callback with parameters of its choosing, but none can know the state
    the CLI advertised.
    """

    @pytest.mark.parametrize(
        "forged",
        [
            pytest.param(_page_chosen_error, id="error-without-state"),
            pytest.param(
                lambda state: f"error={PAGE_CHOSEN}&state=forged",
                id="error-under-a-foreign-state",
            ),
            pytest.param(
                lambda state: f"code={PAGE_CHOSEN}&state=forged",
                id="code-under-a-foreign-state",
            ),
            pytest.param(
                lambda state: f"error={PAGE_CHOSEN}&state=f%C3%A4lschung",
                id="error-under-a-non-ascii-state",
            ),
            pytest.param(
                lambda state: f"error={PAGE_CHOSEN}&state={state}&state=forged",
                id="error-under-a-repeated-state-advertised-first",
            ),
            pytest.param(
                lambda state: f"error={PAGE_CHOSEN}&state=forged&state={state}",
                id="error-under-a-repeated-state-advertised-last",
            ),
            pytest.param(
                lambda state: f"error={PAGE_CHOSEN}&state={state}&state=",
                id="error-under-the-state-and-a-blank-one",
            ),
            pytest.param(
                lambda state: f"error={PAGE_CHOSEN}&state=&state={state}",
                id="error-under-a-blank-state-and-the-state",
            ),
        ],
    )
    def test_a_forged_callback_is_ignored_and_the_genuine_one_completes_the_login(
        self,
        sbplus: Sbplus,
        broker: FakeBroker,
        browser: FakeBrowser,
        forged: Callable[[str], str],
    ) -> None:
        # Given a page that requests the callback before the browser does
        browser.forge_first(forged)

        # When the genuine callback follows
        result = login(sbplus, browser.redirect_uri)

        # Then the forgery was turned away without ending the wait, the
        # operator was told, and only the genuine code was exchanged
        assert result.exit_code == 0, result.output
        assert browser.statuses[0] == _BAD_REQUEST
        assert _IGNORED_NOTICE in result.flat_stderr
        assert PAGE_CHOSEN not in result.output
        assert exchanged_code(broker) == browser.code

    def test_a_forged_callback_under_a_foreign_authority_is_ignored(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a page reached through DNS rebinding, which requests the
        # callback under its own host name and without the state
        browser.forge_first(_page_chosen_error, authority="rebound.example:80")

        # When the genuine callback follows
        result = login(sbplus, browser.redirect_uri)

        # Then neither the foreign authority nor the error ended the wait,
        # and the page it was answered with is ours, quoting nothing it sent
        assert result.exit_code == 0, result.output
        assert browser.statuses[0] == _BAD_REQUEST
        assert _IGNORED_PAGE in browser.pages[0]
        assert PAGE_CHOSEN not in browser.pages[0]
        assert "rebound.example" not in browser.pages[0]
        assert "rebound.example" not in result.output
        assert exchanged_code(broker) == browser.code

    def test_a_flood_of_forged_callbacks_is_noted_once_and_the_login_completes(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a page that requests the callback over and over first
        for _ in range(_FLOOD):
            browser.forge_first(_page_chosen_error)

        # When the genuine callback follows
        result = login(sbplus, browser.redirect_uri)

        # Then every forgery was turned away, the operator was told once,
        # and the genuine callback still completed the login
        assert result.exit_code == 0, result.output
        assert browser.statuses.count(_BAD_REQUEST) == _FLOOD
        assert result.flat_stderr.count(_IGNORED_NOTICE) == 1
        assert exchanged_code(broker) == browser.code

    @pytest.mark.parametrize(
        "forged",
        [
            pytest.param(
                lambda state: f"code=first&code=second&state={state}", id="two-codes"
            ),
            pytest.param(
                lambda state: f"code=first&code=&state={state}",
                id="a-code-and-a-blank-one",
            ),
        ],
    )
    def test_a_forged_callback_repeating_its_code_under_the_state_aborts_the_login(
        self,
        sbplus: Sbplus,
        broker: FakeBroker,
        browser: FakeBrowser,
        forged: Callable[[str], str],
    ) -> None:
        # Given a callback with the state, so from the authorization server,
        # that names its code twice
        browser.forge_first(forged)

        # When it reaches the listener
        result = login(sbplus, browser.redirect_uri)

        # Then neither code is redeemed and the login is refused as malformed
        assert result.exit_code == 2, result.output
        assert REPEATS in result.flat_stderr
        assert broker.oauth.token_requests == []

    def test_a_request_target_that_does_not_parse_is_ignored_quoting_nothing(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a page that requests a target whose authority no URL parser
        # accepts, with text of its choosing inside it
        browser.stray_first(f"http://[{PAGE_CHOSEN}]/callback?error=x")

        # When the genuine callback follows
        result = login(sbplus, browser.redirect_uri)

        # Then the request was refused with a page of our own, nothing it
        # sent reached the terminal, and the login completed
        assert result.exit_code == 0, result.output
        assert browser.statuses[0] == _BAD_REQUEST
        assert PAGE_CHOSEN not in browser.pages[0]
        assert PAGE_CHOSEN not in result.stderr
        assert "Traceback" not in result.stderr
        assert exchanged_code(broker) == browser.code

    def test_a_blank_oauth_parameter_alone_is_not_a_callback(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a request whose only OAuth parameter is blank
        browser.stray_first("/callback?error=")

        # When the genuine callback follows
        result = login(sbplus, browser.redirect_uri)

        # Then it was answered as any other unrelated request
        assert result.exit_code == 0, result.output
        assert browser.statuses[0] == _NOT_FOUND
        assert _IGNORED_NOTICE not in result.flat_stderr
        assert exchanged_code(broker) == browser.code

    def test_connections_reset_before_their_answer_leave_no_traceback(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a page that sends forged callbacks and other requests and
        # resets each connection before the listener can answer
        for _ in range(_RESETS):
            browser.forge_first(_page_chosen_error, reset=True)
            browser.forge_first(lambda state: "", reset=True)

        # When the genuine callback follows
        result = login(sbplus, browser.redirect_uri)

        # Then the resets put nothing of the listener's internals on stderr,
        # and the login completed
        assert result.exit_code == 0, result.output
        assert "Traceback" not in result.stderr
        assert "Exception occurred" not in result.stderr
        assert exchanged_code(broker) == browser.code

    def test_a_callback_without_the_state_leaves_the_login_waiting_until_its_deadline(
        self,
        sbplus: Sbplus,
        broker: FakeBroker,
        browser: FakeBrowser,
        clock: FakeClock,
    ) -> None:
        # Given an error callback without the state, forged or from a server
        # that does not echo it, and nothing after it
        browser.forge_first(_page_chosen_error)
        browser.never_arrive(lambda: clock.advance(DEFAULT_DEADLINE))

        # When the login waits
        result = login(sbplus, browser.redirect_uri)

        # Then the listener turned it away and kept answering, and the login
        # timed out at its deadline instead of reporting what the request said
        assert browser.statuses == [_BAD_REQUEST, _NOT_FOUND, _NOT_FOUND]
        assert result.exit_code == 2
        assert TIMED_OUT in result.flat
        assert PAGE_CHOSEN not in result.output
        assert broker.oauth.token_requests == []


class TestSilentConnections:
    """A connection that never sends a request cannot hold the listener.

    Any page can open one to the callback port. The listener drops it after
    a short read, and never later than the login's deadline, so these tests
    put the login one second from its deadline: that second is all a silent
    connection costs them.

    Each test also runs where shutting a socket down wakes no read blocked
    on it, as on Windows, so the listener cannot rely on that to let go.
    """

    @pytest.fixture(autouse=True, params=["shutdown-wakes", "shutdown-wakes-nothing"])
    def shutdown(self, request: pytest.FixtureRequest) -> None:
        if request.param == "shutdown-wakes-nothing":
            when(socket.socket).shutdown(...).thenReturn(None)

    def test_a_silent_connection_does_not_keep_the_login_past_its_deadline(
        self,
        sbplus: Sbplus,
        broker: FakeBroker,
        browser: FakeBrowser,
        clock: FakeClock,
    ) -> None:
        # Given a page that holds a silent connection to the listener while
        # the login's last second runs out
        def connect_and_run_out() -> None:
            browser.connect_silently()
            clock.advance(_LAST_SECOND)

        browser.never_arrive(
            lambda: clock.advance(DEFAULT_DEADLINE - _LAST_SECOND),
            connect_and_run_out,
        )

        # When the login waits
        result = login(sbplus, browser.redirect_uri)

        # Then it gave up at its deadline rather than waiting on the connection
        assert browser.statuses == [_NOT_FOUND, _NOT_FOUND, _NOT_FOUND, _NOT_FOUND]
        assert result.exit_code == 2
        assert TIMED_OUT in result.flat
        assert broker.oauth.token_requests == []

    def test_a_request_sent_a_byte_at_a_time_does_not_keep_the_login_past_its_deadline(
        self,
        sbplus: Sbplus,
        broker: FakeBroker,
        browser: FakeBrowser,
        clock: FakeClock,
    ) -> None:
        # Given a page that keeps a request to the listener incomplete, one
        # byte at a time, while the login's last second runs out
        def trickle_and_run_out() -> None:
            browser.trickle()
            clock.advance(_LAST_SECOND)

        browser.never_arrive(
            lambda: clock.advance(DEFAULT_DEADLINE - _LAST_SECOND),
            trickle_and_run_out,
        )

        # When the login waits
        result = login(sbplus, browser.redirect_uri)

        # Then the listener cut the request off and gave up at its deadline
        assert result.exit_code == 2
        assert TIMED_OUT in result.flat
        browser.join()
        assert browser.trickles_cut == [True]
        assert broker.oauth.token_requests == []

    def test_a_callback_read_after_the_deadline_is_not_accepted(
        self,
        sbplus: Sbplus,
        broker: FakeBroker,
        browser: FakeBrowser,
        clock: FakeClock,
    ) -> None:
        # Given a login whose deadline passes while the listener is reading
        # the genuine callback
        browser.mid_callback(lambda: clock.advance(DEFAULT_DEADLINE + _LAST_SECOND))

        # When the rest of the callback arrives
        result = login(sbplus, browser.redirect_uri)

        # Then the login timed out rather than redeem a late code
        assert result.exit_code == 2, result.output
        assert TIMED_OUT in result.flat
        assert broker.oauth.token_requests == []

    def test_a_callback_after_a_silent_connection_completes_the_login(
        self,
        sbplus: Sbplus,
        broker: FakeBroker,
        browser: FakeBrowser,
        clock: FakeClock,
    ) -> None:
        # Given a login one second from its deadline, and a page holding a
        # silent connection to the listener
        browser.before_callback(
            lambda: clock.advance(DEFAULT_DEADLINE - _LAST_SECOND),
            browser.connect_silently,
        )

        # When the genuine callback follows
        result = login(sbplus, browser.redirect_uri)

        # Then the listener dropped the silent connection and served it
        assert result.exit_code == 0, result.output
        assert exchanged_code(broker) == browser.code
