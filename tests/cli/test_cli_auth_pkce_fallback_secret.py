"""Which client secret an existing credential's PKCE fallback sends (old#826).

Each test re-logs an existing sand credential through ``sbplus auth login``
and reads the secret off the form the fake authorization server received.
"""

from __future__ import annotations

import io
from typing import Mapping, Optional, Union

import pytest

from smartbroker_plus_sdk import (
    Environment,
    FileTokenCache,
    resolve_environment,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
)
from tests._fake_clock import (
    FakeClock,
)
from tests._seeding import (
    Seeder,
)
from tests._token_state import (
    EXPIRED,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

_SUPPLIED_SECRET = "supplied-secret"  # pragma: allowlist secret
_CACHED_SECRET = "cached-secret"  # pragma: allowlist secret
_TYPED_SECRET = "typed-secret"  # pragma: allowlist secret
_SAND_CLIENT_ID = "sand-client"
_SECRET_ENV = "SMARTBROKER_CLIENT_SECRET"  # pragma: allowlist secret
_SAND_KEY = f"{resolve_environment(Environment.SAND).api_base_url}|{_SAND_CLIENT_ID}"
_SECRET_PROMPT = "Client secret:"  # pragma: allowlist secret
_SECRET_REQUIRED = "Client secret is required"  # pragma: allowlist secret
_PASTE_PROMPT = "paste the full callback URL"
_OFFER_DELAY = 10.0


def _login(
    sbplus: Sbplus,
    browser: Optional[FakeBrowser],
    *args: str,
    input: Union[str, io.IOBase, None] = None,
    tty: bool = False,
    env: Optional[Mapping[str, str]] = None,
) -> CliResult:
    """``auth login`` with global ``args``; pass ``browser`` when PKCE runs."""
    redirect = ["--redirect-uri", browser.redirect_uri] if browser else []
    return sbplus(*redirect, *args, "auth", "login", input=input, tty=tty, env=env)


def _login_sand(
    sbplus: Sbplus,
    browser: Optional[FakeBrowser],
    *args: str,
    input: Union[str, io.IOBase, None] = None,
    tty: bool = False,
    env: Optional[Mapping[str, str]] = None,
) -> CliResult:
    return _login(
        sbplus, browser, *args, "--env", "sand", input=input, tty=tty, env=env
    )


def _exchanged_secret(broker: FakeBroker) -> str:
    """The client secret on the last token request, which must be the exchange."""
    form = broker.oauth.forms()[-1]
    assert form["grant_type"] == "authorization_code"
    return form["client_secret"]


class TestPkceFallbackClientSecret:
    """Which client secret an existing credential's PKCE fallback sends.

    Regression for old#826: ``logout`` leaves the preferences row without a
    token, and the fallback used to send an empty secret, which a
    confidential client's authorization server rejects.
    """

    def _prefs_only(self, seed: Seeder) -> None:
        seed.prefs_row(_SAND_KEY, "sand", None, "sand")

    def _expired(
        self, seed: Seeder, client_secret: Optional[str] = _CACHED_SECRET
    ) -> None:
        seed.credential(
            "sand",
            client_id=_SAND_CLIENT_ID,
            token=EXPIRED,
            client_secret=client_secret,
            active=False,
        )

    def test_preferences_only_credential_exchanges_with_the_supplied_secret(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        self._prefs_only(seed)

        result = _login_sand(sbplus, browser, "--client-secret", _SUPPLIED_SECRET)

        assert result.exit_code == 0, result.output
        assert len(broker.oauth.token_requests) == 1
        assert _exchanged_secret(broker) == _SUPPLIED_SECRET

    def test_preferences_only_credential_prompts_for_the_secret_on_a_tty(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        self._prefs_only(seed)

        result = _login_sand(sbplus, browser, input=f"{_TYPED_SECRET}\n", tty=True)

        assert result.exit_code == 0, result.output
        assert _SECRET_PROMPT in result.output
        assert len(broker.oauth.token_requests) == 1
        assert _exchanged_secret(broker) == _TYPED_SECRET

    def test_preferences_only_credential_without_a_tty_fails_before_the_exchange(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        self._prefs_only(seed)

        result = _login_sand(sbplus, None)

        assert result.exit_code != 0
        assert _SECRET_REQUIRED in result.output
        assert broker.requests == []

    def test_non_interactive_run_fails_instead_of_prompting_on_a_tty(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        self._prefs_only(seed)

        result = _login_sand(
            sbplus, None, "--non-interactive", input=f"{_TYPED_SECRET}\n", tty=True
        )

        assert result.exit_code != 0
        assert _SECRET_REQUIRED in result.output
        assert _SECRET_PROMPT not in result.output
        assert broker.requests == []

    def test_failed_refresh_falls_back_with_the_cached_secret_without_prompting(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        self._expired(seed)
        broker.oauth.reject_refresh()

        result = _login_sand(sbplus, browser, input=f"{_TYPED_SECRET}\n", tty=True)

        assert result.exit_code == 0, result.output
        assert _exchanged_secret(broker) == _CACHED_SECRET
        assert _SECRET_PROMPT not in result.output

    def test_supplied_secret_outranks_the_cached_one_on_the_fallback(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        self._expired(seed)
        broker.oauth.reject_refresh()

        result = _login_sand(sbplus, browser, "--client-secret", _SUPPLIED_SECRET)

        assert result.exit_code == 0, result.output
        assert _exchanged_secret(broker) == _SUPPLIED_SECRET

    def test_environment_secret_outranks_the_cached_one_on_the_fallback(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        self._expired(seed)
        broker.oauth.reject_refresh()

        result = _login_sand(sbplus, browser, env={_SECRET_ENV: _SUPPLIED_SECRET})

        assert result.exit_code == 0, result.output
        assert _exchanged_secret(broker) == _SUPPLIED_SECRET

    def test_picker_selection_keeps_its_cached_secret_over_the_environment_one(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        self._expired(seed)
        broker.oauth.reject_refresh()

        result = _login(
            sbplus, browser, input="1\n", env={_SECRET_ENV: _SUPPLIED_SECRET}
        )

        assert result.exit_code == 0, result.output
        assert _exchanged_secret(broker) == _CACHED_SECRET

    def test_picker_selection_without_a_cached_secret_prompts_instead_of_using_the_env(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        self._expired(seed, client_secret=None)
        broker.oauth.reject_refresh()

        result = _login(
            sbplus,
            browser,
            input=f"1\n{_TYPED_SECRET}\n",
            tty=True,
            env={_SECRET_ENV: _SUPPLIED_SECRET},
        )

        assert result.exit_code == 0, result.output
        assert _SECRET_PROMPT in result.output
        assert _exchanged_secret(broker) == _TYPED_SECRET

    @pytest.mark.parametrize(
        ("non_interactive", "prompted"), [(False, True), (True, False)]
    )
    def test_paste_prompt_follows_the_shared_tty_probe(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        non_interactive: bool,
        prompted: bool,
    ) -> None:
        """``--manual`` makes the offer immediate, so the probe's verdict shows."""
        # Given a terminal, and a fresh login that asks for the paste prompt at once
        flags = ["--non-interactive"] if non_interactive else []

        # When the callback arrives on its own
        result = sbplus(
            "--redirect-uri",
            browser.redirect_uri,
            *flags,
            "--client-id",
            _SAND_CLIENT_ID,
            "--client-secret",
            _SUPPLIED_SECRET,
            "auth",
            "login",
            "--env",
            "sand",
            "--manual",
            input=browser.stdin("y\n\n", paste=False, prompt_first=prompted),
            tty=True,
        )

        # Then only a run that may prompt offered the paste prompt
        assert result.exit_code == 0, result.output
        assert (_PASTE_PROMPT in result.output) is prompted

    def test_manual_offers_the_paste_prompt_at_once_on_the_environment_fallback(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        clock: FakeClock,
    ) -> None:
        # Given a sand credential whose token is expired and cannot be refreshed
        self._expired(seed)
        broker.oauth.reject_refresh()

        # When it is re-logged in by environment with --manual, and the
        # callback URL is pasted
        result = sbplus(
            "--redirect-uri",
            browser.redirect_uri,
            "auth",
            "login",
            "--env",
            "sand",
            "--manual",
            input=browser.stdin(),
            tty=True,
        )

        # Then the browser flow offered the paste prompt without the delay
        assert result.exit_code == 0, result.output
        assert _PASTE_PROMPT in result.output
        assert clock.elapsed < _OFFER_DELAY

    def test_manual_offers_the_paste_prompt_at_once_on_the_picker_fallback(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        clock: FakeClock,
    ) -> None:
        # Given a sand credential whose token is expired and cannot be refreshed
        self._expired(seed)
        broker.oauth.reject_refresh()

        # When it is chosen in the picker with --manual, and the callback
        # URL is pasted
        result = sbplus(
            "--redirect-uri",
            browser.redirect_uri,
            "auth",
            "login",
            "--manual",
            input=browser.stdin("1\n"),
            tty=True,
        )

        # Then the browser flow offered the paste prompt without the delay
        assert result.exit_code == 0, result.output
        assert _PASTE_PROMPT in result.output
        assert clock.elapsed < _OFFER_DELAY

    def test_fallback_login_caches_the_secret_it_used(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        self._prefs_only(seed)

        result = _login_sand(sbplus, browser, "--client-secret", _SUPPLIED_SECRET)

        assert result.exit_code == 0, result.output
        cached = FileTokenCache(seed.cache_dir).load(_SAND_KEY)
        assert cached is not None
        assert cached.client_secret == _SUPPLIED_SECRET
        assert cached.access_token == broker.oauth.latest.access_token
