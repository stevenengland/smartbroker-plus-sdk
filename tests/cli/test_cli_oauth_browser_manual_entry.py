"""Finishing ``sbplus auth login`` by pasting the callback URL.

A browser that cannot reach the loopback listener can still complete the
login: the operator pastes the callback URL at the manual-entry prompt,
offered on ``--manual`` or once an interactive run has waited long enough.
"""

from __future__ import annotations

from typing import Callable, Iterator

import pytest
import typer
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
    CONSENT_AND_DEFAULT_ALIAS,
    DEFAULT_DEADLINE,
    JUST_SHORT,
    PAGE_CHOSEN,
    REPEATS,
    TIMED_OUT,
    exchanged_code,
    login,
)

_PASTE_PROMPT = "paste the full callback URL"
_OFFER_DELAY = 10.0
_STATE_MISMATCH = "State mismatch"
_NOT_A_URL = "could not be read as a URL"


def _paste_at_the_prompt(browser: FakeBrowser, query: Callable[[str], str]) -> None:
    """Answer the paste prompt with ``query(<advertised state>)`` on the callback URI.

    Stubs the prompt rather than feeding stdin, whose test stream decodes
    strictly: a terminal under the C locale hands undecodable bytes on as
    lone surrogates, which only a prompt answer can carry here. Every other
    prompt takes its default, and the browser never calls the listener back.
    """
    browser.never_arrive()

    def answer(text: str, *args: object, **kwargs: object) -> object:
        if _PASTE_PROMPT not in text:
            return kwargs.get("default", "")
        state = browser.authorize_params()["state"]
        return f"{browser.redirect_uri}?{query(state)}"

    when(typer).prompt(...).thenAnswer(answer)


class TestManualCallbackEntry:
    """A browser that cannot reach the listener can still finish the login."""

    def test_pasting_the_callback_url_completes_the_login(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a listener the browser cannot reach
        pasted = browser.stdin(CONSENT_AND_DEFAULT_ALIAS)

        # When the user pastes the callback URL at the --manual prompt
        result = login(sbplus, browser.redirect_uri, "--manual", input=pasted, tty=True)

        # Then the login completes on the pasted code, exchanged under the
        # redirect URI the flow advertised
        assert result.exit_code == 0, result.output
        assert _PASTE_PROMPT in result.output
        assert browser.statuses == []
        assert exchanged_code(broker) == browser.code
        assert broker.oauth.forms()[0]["redirect_uri"] == browser.redirect_uri

    def test_a_pasted_url_bearing_a_foreign_state_is_rejected(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a pasted URL from a different run
        browser.wrong_state("forged")
        pasted = browser.stdin(CONSENT_AND_DEFAULT_ALIAS)

        # When it is pasted at the prompt
        result = login(sbplus, browser.redirect_uri, "--manual", input=pasted, tty=True)

        # Then the login is refused and no code is exchanged
        assert result.exit_code == 2
        assert "State mismatch" in result.output
        assert broker.oauth.token_requests == []

    @pytest.mark.parametrize(
        "query",
        [
            pytest.param(lambda state: "code=pasted&state=fälschung", id="non-ascii"),
            pytest.param(lambda state: "code=pasted&state=\udcff", id="lone-surrogate"),
            pytest.param(
                lambda state: f"code=pasted&state={state}&state=forged",
                id="repeated-advertised-first",
            ),
            pytest.param(
                lambda state: f"code=pasted&state=forged&state={state}",
                id="repeated-advertised-last",
            ),
            pytest.param(
                lambda state: f"code=pasted&state={state}&state=",
                id="the-state-and-a-blank-one",
            ),
        ],
    )
    def test_a_pasted_url_not_carrying_exactly_the_state_is_a_state_mismatch(
        self,
        sbplus: Sbplus,
        broker: FakeBroker,
        browser: FakeBrowser,
        query: Callable[[str], str],
    ) -> None:
        # Given a pasted URL whose state is not the advertised one, alone
        _paste_at_the_prompt(browser, query)

        # When it is pasted at the prompt
        result = login(sbplus, browser.redirect_uri, "--manual", tty=True)

        # Then the login is refused as a state mismatch, nothing exchanged
        assert result.exit_code == 2, result.output
        assert _STATE_MISMATCH in result.stderr
        assert broker.oauth.token_requests == []

    @pytest.mark.parametrize(
        "query",
        [
            pytest.param(
                lambda state: f"error=access_denied&error=other&state={state}",
                id="two-errors",
            ),
            pytest.param(
                lambda state: f"error=access_denied&error=&state={state}",
                id="an-error-and-a-blank-one",
            ),
        ],
    )
    def test_a_pasted_url_repeating_its_error_is_refused_as_malformed(
        self,
        sbplus: Sbplus,
        broker: FakeBroker,
        browser: FakeBrowser,
        query: Callable[[str], str],
    ) -> None:
        # Given a pasted URL with the state that repeats the error
        _paste_at_the_prompt(browser, query)

        # When it is pasted at the prompt
        result = login(sbplus, browser.redirect_uri, "--manual", tty=True)

        # Then neither error is believed and the login is refused
        assert result.exit_code == 2, result.output
        assert REPEATS in result.flat_stderr
        assert "access_denied" not in result.stderr
        assert broker.oauth.token_requests == []

    def test_a_pasted_url_that_does_not_parse_is_asked_for_again(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a paste whose authority no URL parser accepts, then the
        # genuine callback
        browser.never_arrive()
        pastes: Iterator[Callable[[str], str]] = iter(
            [
                lambda state: f"http://[{PAGE_CHOSEN}]/callback?code=x&state={state}",
                lambda state: f"{browser.redirect_uri}?code={browser.code}&state={state}",
            ]
        )

        def answer(text: str, *args: object, **kwargs: object) -> object:
            if _PASTE_PROMPT not in text:
                return kwargs.get("default", "")
            return next(pastes)(browser.authorize_params()["state"])

        when(typer).prompt(...).thenAnswer(answer)

        # When both are pasted at the prompt
        result = login(sbplus, browser.redirect_uri, "--manual", tty=True)

        # Then the first was refused in words of our own and the second
        # completed the login
        assert result.exit_code == 0, result.output
        assert _NOT_A_URL in result.flat_stderr
        assert PAGE_CHOSEN not in result.stderr
        assert "Traceback" not in result.stderr
        assert exchanged_code(broker) == browser.code

    def test_a_pasted_url_carrying_an_error_surfaces_that_error(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given the authorization server sent the browser an error
        browser.error("access_denied")
        pasted = browser.stdin(CONSENT_AND_DEFAULT_ALIAS)

        # When the URL is pasted at the prompt
        result = login(sbplus, browser.redirect_uri, "--manual", input=pasted, tty=True)

        # Then that error is what the login reports
        assert result.exit_code == 2
        assert "access_denied" in result.stderr
        assert broker.oauth.token_requests == []

    def test_a_pasted_url_carrying_an_error_under_a_foreign_state_is_a_state_mismatch(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a pasted error callback that answers a different run
        browser.error("access_denied")
        browser.wrong_state("forged")
        pasted = browser.stdin(CONSENT_AND_DEFAULT_ALIAS)

        # When it is pasted at the prompt
        result = login(sbplus, browser.redirect_uri, "--manual", input=pasted, tty=True)

        # Then the state is judged before the error: the mismatch is reported
        # and the error the URL carries is not
        assert result.exit_code == 2
        assert "State mismatch" in result.stderr
        assert "access_denied" not in result.stderr
        assert broker.oauth.token_requests == []

    def test_a_callback_arriving_during_the_prompt_still_wins(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a prompt that the user is still staring at
        unanswered = browser.stdin(
            CONSENT_AND_DEFAULT_ALIAS, paste=False, prompt_first=True
        )

        # When the real callback arrives after all
        result = login(
            sbplus, browser.redirect_uri, "--manual", input=unanswered, tty=True
        )

        # Then the delivered code wins over the unanswered prompt
        assert result.exit_code == 0, result.output
        assert _PASTE_PROMPT in result.output
        assert exchanged_code(broker) == browser.code

    def test_manual_entry_is_withheld_from_a_run_without_a_terminal(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a run that asked for manual entry but may not prompt at all
        # When the callback arrives
        result = login(sbplus, browser.redirect_uri, "--manual")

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
        clock.stop_at(_OFFER_DELAY - JUST_SHORT)

        # When the callback arrives meanwhile
        result = login(sbplus, browser.redirect_uri, tty=True)

        # Then the login completed without the offer having appeared
        assert result.exit_code == 0, result.output
        assert _PASTE_PROMPT not in result.output
        assert exchanged_code(broker) == browser.code

    def test_an_interactive_run_offers_the_prompt_once_the_delay_has_passed(
        self,
        sbplus: Sbplus,
        broker: FakeBroker,
        browser: FakeBrowser,
        clock: FakeClock,
    ) -> None:
        # Given an interactive run whose browser cannot reach the listener,
        # and a user ready to paste the callback URL
        pasted = browser.stdin(CONSENT_AND_DEFAULT_ALIAS)

        # When the login waits without --manual
        result = login(sbplus, browser.redirect_uri, input=pasted, tty=True)

        # Then the prompt is offered after the delay and the pasted code wins
        assert result.exit_code == 0, result.output
        assert _PASTE_PROMPT in result.output
        assert clock.has_passed(_OFFER_DELAY)
        assert browser.statuses == []
        assert exchanged_code(broker) == browser.code

    def test_a_run_without_a_terminal_is_never_offered_the_prompt(
        self,
        sbplus: Sbplus,
        broker: FakeBroker,
        browser: FakeBrowser,
        clock: FakeClock,
    ) -> None:
        # Given a run without a terminal whose callback never arrives
        browser.never_arrive(lambda: clock.advance(DEFAULT_DEADLINE))

        # When the login waits until its deadline has passed
        result = login(sbplus, browser.redirect_uri)

        # Then it gave up without ever offering the paste prompt
        assert result.exit_code == 2
        assert TIMED_OUT in result.output
        assert _PASTE_PROMPT not in result.output
        assert broker.oauth.token_requests == []
