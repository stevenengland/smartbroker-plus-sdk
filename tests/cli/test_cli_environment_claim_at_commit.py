"""The one-credential-per-environment rule, judged again before a browser login commits.

Any browser login whose row would claim a named environment re-reads the
cache right before it writes, leaving out only the key it writes under, so
a credential that claimed the environment while the browser was open turns
it away.
"""

from __future__ import annotations

from tests._fake_browser import (
    FakeBrowser,
)
from tests._seeding import (
    CLIENT_ID,
    CLIENT_SECRET,
    Seeder,
    api_base_of,
    cache_key,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

_OTHER_CLIENT = "other-client"
_OTHER_KEY = cache_key(api_base_of("sand"), _OTHER_CLIENT)
_KEY = cache_key(api_base_of("sand"), CLIENT_ID)


def _login(sbplus: Sbplus, browser: FakeBrowser, answers: str) -> CliResult:
    return sbplus(
        "--redirect-uri",
        browser.redirect_uri,
        "--client-id",
        CLIENT_ID,
        "--client-secret",
        CLIENT_SECRET,
        "auth",
        "login",
        "--env",
        "sand",
        input=answers,
    )


def _other_sand_login(seed: Seeder) -> None:
    seed.credential("sand", client_id=_OTHER_CLIENT, active=False)


def _held_by(key: str) -> str:
    return (
        f"A 'sand' credential already exists (key {key!r})."
        " Only one credential per environment is allowed."
    )


class TestALoginThatClaimsAnEnvironment:
    def test_a_replaced_credential_logged_in_again_meanwhile_turns_it_away(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser
    ) -> None:
        # Given the sand credential the login replaces is logged in to again
        # by another process while the browser is open
        _other_sand_login(seed)
        browser.before_callback(lambda: _other_sand_login(seed))

        # When a new sand client logs in, replacing it
        result = _login(sbplus, browser, answers="y\ny\n\n")

        # Then the login is refused before it writes its row
        assert result.exit_code == 1, result.output
        assert _held_by(_OTHER_KEY) in result.flat_stderr
        assert len(browser.opened) == 1
        assert seed.cached_keys() == [_OTHER_KEY]
        assert seed.active() is None

    def test_a_configured_credential_without_a_token_is_turned_away_too(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser
    ) -> None:
        # Given a sand credential with only its preferences row, and another
        # sand credential logged in by another process while the browser is
        # open
        seed.prefs_row(_KEY, "sand", None, "sand")
        browser.before_callback(lambda: _other_sand_login(seed))

        # When the configured credential is logged in to
        result = _login(sbplus, browser, answers="")

        # Then the login is refused before it writes a row claiming sand
        assert result.exit_code == 1, result.output
        assert _held_by(_OTHER_KEY) in result.flat_stderr
        assert len(browser.opened) == 1
        assert seed.cached_keys() == [_OTHER_KEY]
        assert seed.active() is None
