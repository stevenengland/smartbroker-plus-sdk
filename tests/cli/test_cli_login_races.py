"""A login whose credential another process logs in again while it runs.

A login reads its credential's row once. Whatever lands after that read,
the login sends only that row's material, to the server that row binds; the
newer row's material goes nowhere, and every note about it hides URL
userinfo.
"""

from __future__ import annotations

import json
import tempfile
import time
from typing import Any

import httpx
import pytest
from mockito import when

from smartbroker_plus_sdk import (
    ActiveCredential,
    CachedToken,
    FileTokenCache,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
)
from tests._seeding import (
    CLIENT_ID,
    Seeder,
)
from tests._token_state import (
    EXPIRED,
    FRESH,
    TokenState,
)
from tests.cli._harness import (
    Sbplus,
)

import tests.cli._auth_cmd_support as support


class TestLoginRacingAnotherLogin:
    """A login whose credential is logged in elsewhere once it has read its row.

    The login acts on the row it read: whatever it sends goes to the server
    that row binds, and nothing of the newer row goes anywhere.
    """

    def test_a_picked_credential_never_sends_another_issuers_cached_secret(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given an expired sand credential, listed by the picker, which another
        # process logs in at a custom server while the operator chooses
        seed.credential(
            "sand",
            base_url=support.BASE_URL,
            token=EXPIRED,
            active=False,
            client_secret=support.CACHED_SECRET,
        )
        broker.oauth.reject_refresh()

        def concurrent_custom_login() -> None:
            seed.custom_server(
                support.CUSTOM_AUTH,
                base_url=support.BASE_URL,
                token=EXPIRED,
                active=False,
                client_secret=support.CUSTOM_SECRET,
            )

        stdin = support.StdinAfter("1\n", concurrent_custom_login)

        # When the operator picks the credential the list showed as sand
        result = support.run_login(
            sbplus, browser, "auth", "login", input=stdin, tty=True
        )

        # Then sand gets only its own cached secret, the custom server's goes
        # nowhere, and the custom login, newer than the row the login read,
        # is kept, left inactive, and said to have superseded sand
        assert result.exit_code == 1, result.output
        assert support.token_grants(broker) == [
            (support.SAND_AUTH_HOST, "refresh_token", support.CACHED_SECRET),
            (support.SAND_AUTH_HOST, "authorization_code", support.CACHED_SECRET),
        ]
        assert "at another authorization server meanwhile" in result.flat_stderr
        cached = FileTokenCache(seed.cache_dir).load(support.ACCOUNT_KEY)
        assert cached is not None
        assert cached.client_secret == support.CUSTOM_SECRET
        assert seed.active() is None

    @pytest.mark.parametrize("token", [EXPIRED, FRESH], ids=["expired", "fresh"])
    def test_a_supplied_secret_reaches_only_the_environment_it_was_given_for(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        token: TokenState,
    ) -> None:
        # Given an expired sand credential that another process logs in at a
        # custom server once this login has read it
        support.sand_relogged_at_custom_after_the_read(seed, broker, token)

        # When it is logged in to by environment with a supplied secret
        result = support.run_login(
            sbplus,
            browser,
            "--client-secret",
            support.TYPED_SECRET,
            "auth",
            "login",
            "--env",
            "sand",
            input=None,
        )

        # Then only sand receives anything, never the custom server's refresh
        # token, and the supplied secret binds the sand login it completes
        assert result.exit_code == 0, result.output
        assert support.token_grants(broker) == [
            (support.SAND_AUTH_HOST, "refresh_token", support.TYPED_SECRET),
            (support.SAND_AUTH_HOST, "authorization_code", support.TYPED_SECRET),
        ]
        support.assert_rebound_to_sand_key(seed)

    def test_a_prompted_login_never_sends_another_issuers_cached_secret(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given the same race, and no secret supplied
        support.sand_relogged_at_custom_after_the_read(seed, broker, EXPIRED)

        # When it is logged in to by environment on a terminal
        result = support.run_login(
            sbplus, browser, "auth", "login", "--env", "sand", input="", tty=True
        )

        # Then sand gets its own cached secret, the custom server's goes
        # nowhere, and the custom login that superseded sand stays inactive
        assert result.exit_code == 1, result.output
        assert "at another authorization server meanwhile" in result.flat_stderr
        assert seed.active() is None
        assert support.oauth_hosts(broker) == [
            support.SAND_AUTH_HOST,
            support.SAND_AUTH_HOST,
        ]
        sent_secrets = [form["client_secret"] for form in broker.oauth.forms()]
        assert sent_secrets == [support.CACHED_SECRET, support.CACHED_SECRET]

    def test_a_refresh_that_loses_to_a_login_at_the_same_server_keeps_that_login(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Given an expired sand credential that another process logs in to
        # again while this login refreshes it
        support.relogin_lands_during_the_refresh(
            seed,
            broker,
            lambda: seed.credential(
                "sand",
                base_url=support.BASE_URL,
                active=False,
                access_token=support.NEWER_ACCESS,
                client_secret=support.CACHED_SECRET,
            ),
        )

        # When it is logged in to by environment
        result = sbplus("auth", "login", "--env", "sand")

        # Then it says the other command's login was kept, and activates it
        assert result.exit_code == 0, result.output
        assert "Logged in as" not in result.output
        assert (
            f"Another command updated sand (test-client @ {support.BASE_URL}) meanwhile;"
            " its tokens were kept." in result.flat
        )
        cached = FileTokenCache(seed.cache_dir).load(support.ACCOUNT_KEY)
        assert cached is not None
        assert cached.access_token == support.NEWER_ACCESS
        assert seed.active() == ActiveCredential(
            base_url=support.BASE_URL, client_id=CLIENT_ID
        )

    def test_a_refresh_that_loses_to_a_login_at_another_server_keeps_that_login(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Given the login that lands during the refresh is at a custom server
        support.relogin_lands_during_the_refresh(
            seed,
            broker,
            lambda: seed.custom_server(
                support.CUSTOM_AUTH,
                base_url=support.BASE_URL,
                active=False,
                client_secret=support.CUSTOM_SECRET,
            ),
        )

        # When the sand credential is logged in to by environment
        result = sbplus("auth", "login", "--env", "sand")

        # Then the refresh sent only sand's own material to sand, and the
        # custom login is kept, bound to its own server, and left inactive,
        # since the login asked for sand: it says that sand was superseded
        assert result.exit_code == 1, result.output
        assert support.token_grants(broker) == [
            (support.SAND_AUTH_HOST, "refresh_token", support.CACHED_SECRET)
        ]
        assert "Logged in as" not in result.output
        assert (
            f"Another command logged sand (test-client @ {support.BASE_URL}) in"
            " at another authorization server meanwhile" in result.flat
        )
        cached = FileTokenCache(seed.cache_dir).load(support.ACCOUNT_KEY)
        assert cached is not None
        assert (cached.issuer, cached.client_secret) == (
            support.CUSTOM_AUTH,
            support.CUSTOM_SECRET,
        )
        assert seed.active() is None

    def test_a_refresh_that_loses_to_a_row_without_its_server_leaves_it_inactive(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Given the row that lands during the refresh binds no server, as one
        # an earlier release writes
        support.relogin_lands_during_the_refresh(
            seed,
            broker,
            lambda: FileTokenCache(seed.cache_dir).save(
                support.ACCOUNT_KEY,
                CachedToken(
                    access_token=support.NEWER_ACCESS,
                    refresh_token="refresh-newer",
                    expires_at=time.time() + 3600,
                    client_secret=support.CACHED_SECRET,
                ),
            ),
        )

        # When the sand credential is logged in to by environment
        result = sbplus("auth", "login", "--env", "sand")

        # Then the newer row is kept but not activated: nothing says it is sand
        assert result.exit_code == 1, result.output
        assert "at another authorization server meanwhile" in result.flat
        cached = FileTokenCache(seed.cache_dir).load(support.ACCOUNT_KEY)
        assert cached is not None
        assert (cached.access_token, cached.issuer) == (support.NEWER_ACCESS, None)
        assert seed.active() is None

    def test_a_refresh_whose_winner_is_logged_out_before_activation_activates_nothing(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Given a login at the same server lands during the refresh, and is
        # logged out right after the refresh lost its write to it
        support.relogin_lands_during_the_refresh(
            seed,
            broker,
            lambda: seed.credential(
                "sand",
                base_url=support.BASE_URL,
                active=False,
                access_token=support.NEWER_ACCESS,
                client_secret=support.CACHED_SECRET,
            ),
        )
        _logout_before_the_winner_is_read(seed)

        # When the sand credential is logged in to by environment
        result = sbplus("auth", "login", "--env", "sand")

        # Then no credential without a token is made active, and the login
        # says it was logged out meanwhile
        assert result.exit_code == 2, result.output
        assert "was logged out meanwhile" in result.flat_stderr
        assert "Logged in as" not in result.output
        assert FileTokenCache(seed.cache_dir).load(support.ACCOUNT_KEY) is None
        assert seed.active() is None

    def test_a_refresh_that_loses_to_a_row_whose_server_does_not_verify_leaves_it_inactive(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Given the row that lands names sand's server, but as prod's, which
        # does not declare it, so it binds no server
        support.relogin_lands_during_the_refresh(
            seed,
            broker,
            lambda: FileTokenCache(seed.cache_dir).save(
                support.ACCOUNT_KEY,
                CachedToken(
                    access_token=support.NEWER_ACCESS,
                    refresh_token="refresh-newer",
                    expires_at=time.time() + 3600,
                    client_secret=support.CACHED_SECRET,
                    issuer=support.SAND_AUTH_URL,
                    environment="prod",
                    alias="sand",
                ),
            ),
        )

        # When the sand credential is logged in to by environment
        result = sbplus("auth", "login", "--env", "sand")

        # Then the newer row is kept but not activated
        assert result.exit_code == 1, result.output
        assert "at another authorization server meanwhile" in result.flat
        assert seed.active() is None


def _logout_before_the_winner_is_read(seed: Seeder) -> None:
    """Remove the row just before the login reads it a second time.

    The first read is the login's one read of its row; the second is its
    look at the row it lost its write to. The row is dropped from the file
    directly, as a logout that committed just before that look leaves it:
    the look holds the cache lock, which a logout through the cache would
    wait for.
    """
    cache = FileTokenCache(seed.cache_dir)
    original = FileTokenCache.read_row
    reads: list[str] = []

    def reading(wanted: str) -> Any:
        if wanted == support.ACCOUNT_KEY:
            reads.append(wanted)
            if len(reads) == 2:
                path = seed.cache_dir / "tokens.json"
                rows = json.loads(path.read_text(encoding="utf-8"))
                rows.pop(wanted)
                path.write_text(json.dumps(rows), encoding="utf-8")
        return original(cache, wanted)

    when(FileTokenCache).read_row(...).thenAnswer(reading)


class TestNotesHideUrlCredentials:
    """The notes about a credential name its base URL without userinfo."""

    def test_the_note_on_a_login_cached_without_its_server(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        support.sand_with_userinfo(seed, legacy=True)

        result = support.run_login(
            sbplus,
            browser,
            "--client-secret",
            support.TYPED_SECRET,
            "auth",
            "login",
            "--env",
            "sand",
            input=None,
        )

        assert result.exit_code == 0, result.output
        support.assert_named_without_userinfo(
            result, support.SHOWN_SAND, "was cached by an earlier release"
        )

    def test_the_note_on_a_refresh_that_lost_to_another_login(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        support.sand_with_userinfo(seed)
        pending = [
            lambda: support.sand_with_userinfo(
                seed, token=FRESH, access_token=support.NEWER_ACCESS
            )
        ]

        def login_lands(request: httpx.Request) -> httpx.Response:
            while pending:
                pending.pop()()
            return broker.oauth.answer(request)

        broker.on("POST", support.SAND_TOKEN_PATH, answer=login_lands)

        result = sbplus("auth", "login", "--env", "sand")

        assert result.exit_code == 0, result.output
        support.assert_named_without_userinfo(
            result, support.SHOWN_SAND, "Another command updated"
        )

    def test_the_note_on_a_logout_without_a_request(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        support.sand_with_userinfo(seed, active=True, legacy=True)

        result = sbplus("auth", "logout")

        assert result.exit_code == 0, result.output
        support.assert_named_without_userinfo(
            result, support.SHOWN_SAND, "records no authorization server"
        )

    def test_the_message_on_a_preferences_write_that_failed(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        support.sand_with_userinfo(seed, active=True)
        support.fail_store_write(support.SECOND_STORE_WRITE_FAILS)

        result = support.run_login(
            sbplus,
            browser,
            "--base-url",
            support.BASE_WITH_USERINFO,
            *support.CUSTOM_LOGIN[2:],
            input="\n",
        )

        assert result.exit_code == 1, result.output
        support.assert_named_without_userinfo(
            result, support.SHOWN_CUSTOM, "could not write its preferences"
        )

    def test_the_message_on_an_activation_that_failed(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        when(tempfile).mkstemp(
            ...
        ).thenCallOriginalImplementation().thenCallOriginalImplementation().thenRaise(
            support.READ_ONLY
        )

        result = support.run_login(
            sbplus,
            browser,
            "--base-url",
            support.BASE_WITH_USERINFO,
            *support.FLAGGED_SAND_LOGIN[2:],
        )

        assert result.exit_code == 1, result.output
        support.assert_named_without_userinfo(
            result, support.SHOWN_SAND, "could not make it the active credential"
        )
