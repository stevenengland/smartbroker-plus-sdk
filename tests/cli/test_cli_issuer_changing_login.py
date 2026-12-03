"""A login that moves a credential to another authorization server, and what follows its commit.

The token row is the login's commit: it carries the new pair with the server
that issued it, so every later command sends that pair only there, whatever
fails after the row is written.
"""

from __future__ import annotations

import tempfile

import pytest
from mockito import unstub, when

from smartbroker_plus_sdk import (
    ActiveCredential,
    FileTokenCache,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
)
from tests._recorded_requests import (
    form_of,
)
from tests._seeding import (
    CLIENT_ID,
    CLIENT_SECRET,
    Seeder,
)
from tests._token_state import (
    EXPIRED,
)
from tests.cli._cache_race import (
    after_first_row_read,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._selector_conflict import (
    SAND_AUTH_BASE,
    selector_conflict,
)

import tests.cli._auth_cmd_support as support


class TestActivationAfterTheLogin:
    """The token row is the login's commit; activating it can fail after it."""

    def test_an_activation_that_fails_is_reported_as_such(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given only the third store write fails: the active pointer's
        when(tempfile).mkstemp(
            ...
        ).thenCallOriginalImplementation().thenCallOriginalImplementation().thenRaise(
            support.READ_ONLY
        )

        # When a login completes its exchange
        result = support.run_login(sbplus, browser, *support.flagged_sand_login())

        # Then the saved credential is reported, and its activation as failed
        assert result.exit_code == 1, result.output
        assert "Logged in" not in result.output
        assert (
            f"Saved sand ({CLIENT_ID} @ {support.BASE_URL}), but could not make it the"
            " active credential" in result.flat_stderr
        )
        assert "Read-only file system" in result.flat_stderr
        assert "Run 'sbplus auth login --env sand' to activate it" in (
            result.flat_stderr
        )
        assert seed.cached_keys() == [support.ACCOUNT_KEY]
        assert list(seed.stored_prefs()) == [support.ACCOUNT_KEY]
        assert seed.active() is None

        # And the named command activates this credential, not another
        unstub()
        activated = sbplus("auth", "login", "--env", "sand")
        assert activated.exit_code == 0, activated.output
        assert seed.active() == ActiveCredential(
            base_url=support.BASE_URL, client_id=CLIENT_ID
        )
        assert support.grants(broker) == ["authorization_code"]

    def test_a_failed_activation_names_the_alias_of_a_custom_login(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        when(tempfile).mkstemp(
            ...
        ).thenCallOriginalImplementation().thenCallOriginalImplementation().thenRaise(
            support.READ_ONLY
        ).thenCallOriginalImplementation()

        result = support.run_login(
            sbplus, browser, *support.CUSTOM_LOGIN, input="y\n\n"
        )

        assert result.exit_code == 1, result.output
        assert "Run 'sbplus auth use auth.example.com' to activate it" in (
            result.flat_stderr
        )
        activated = sbplus("auth", "use", "auth.example.com")
        assert activated.exit_code == 0, activated.output
        assert seed.active() == ActiveCredential(
            base_url=support.BASE_URL, client_id=CLIENT_ID
        )


class TestIssuerChangingLogin:
    """A re-login at another authorization server under the same key."""

    @pytest.mark.parametrize("command", ["refresh", "logout", "data"])
    @pytest.mark.parametrize(
        ("failure", "issuer_host", "refresh_token"),
        [
            pytest.param(
                support.SECOND_STORE_WRITE_FAILS,
                support.CUSTOM_AUTH_HOST,
                "refresh-token-1",
                id="after-the-token-row",
            ),
            pytest.param(
                support.FIRST_STORE_WRITE_FAILS,
                support.SAND_AUTH_HOST,
                "refresh-sand",
                id="before-the-token-row",
            ),
        ],
    )
    def test_a_failed_login_leaves_each_pair_with_its_own_issuer(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        failure: str,
        issuer_host: str,
        refresh_token: str,
        command: str,
    ) -> None:
        # Given a sand login, replaced at a custom server by a login whose
        # store write fails, with every pair already expired
        seed.credential("sand", base_url=support.BASE_URL, token=EXPIRED)
        broker.oauth.expires_in = 0
        support.fail_store_write(failure)
        failed = support.run_login(sbplus, browser, *support.CUSTOM_LOGIN, input="\n")
        assert failed.exit_code == 1, failed.output
        sent_before = len(support.oauth_hosts(broker))

        # When a later command uses the cached credential
        support.cached_oauth_use(sbplus, broker, command)

        # Then the pair it sends goes to the server that issued it
        sent = support.oauth_requests(broker)[sent_before:]
        assert [request.url.host for request in sent] == [issuer_host]
        assert form_of(sent[0])["refresh_token"] == refresh_token

    @pytest.mark.parametrize("command", ["refresh", "logout", "data"])
    def test_after_a_successful_issuer_change_the_new_issuer_is_used(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        command: str,
    ) -> None:
        # Given a sand login replaced by a custom-server login for the same key
        seed.credential("sand", base_url=support.BASE_URL, token=EXPIRED)
        broker.oauth.expires_in = 0
        login = support.run_login(sbplus, browser, *support.CUSTOM_LOGIN, input="\n")
        assert login.exit_code == 0, login.output

        # When a later command uses the cached credential
        support.cached_oauth_use(sbplus, broker, command)

        # Then it reaches the new issuer only
        assert support.oauth_hosts(broker)[1:] == [support.CUSTOM_AUTH_HOST]

    @pytest.mark.parametrize(
        "rewrite",
        [
            pytest.param(("auth", "refresh"), id="refresh"),
            pytest.param(
                (
                    "--client-secret",
                    "rotated-secret",  # pragma: allowlist secret
                    "auth",
                    "refresh",
                    "--rotate-client-secret",
                ),
                id="secret-rotation",
            ),
            pytest.param(
                ("orders", "cancel", "ord-1", "--portfolio", "P1"), id="renewal"
            ),
        ],
    )
    def test_a_rewritten_row_keeps_the_new_issuer(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        rewrite: tuple[str, ...],
    ) -> None:
        # Given a successful issuer change, its pair already expired
        seed.credential("sand", base_url=support.BASE_URL, token=EXPIRED)
        broker.oauth.expires_in = 0
        assert (
            support.run_login(
                sbplus, browser, *support.CUSTOM_LOGIN, input="\n"
            ).exit_code
            == 0
        )
        broker.on("DELETE", support.CANCEL_PATH, status=204)

        # When a command rewrites the row
        rewritten = sbplus(*rewrite)
        assert rewritten.exit_code == 0, rewritten.output

        # Then the rewritten row still names the new issuer
        cached = FileTokenCache(seed.cache_dir).load(support.ACCOUNT_KEY)
        assert cached is not None
        assert cached.access_token == broker.oauth.latest.access_token
        assert (cached.issuer, cached.environment) == (support.CUSTOM_AUTH, None)
        assert (
            support.written_schema_version(seed, support.ACCOUNT_KEY)
            == support.BOUND_SCHEMA_VERSION
        )
        assert support.oauth_hosts(broker)[1:] == [support.CUSTOM_AUTH_HOST]


class TestPreferencesWriteFailsAfterTheLogin:
    """The token row is the login's commit; a preferences write after it can fail."""

    def test_an_active_credential_is_reported_as_running_as_the_new_login(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        result = support.relogin_whose_preferences_write_fails(
            sbplus, seed, browser, active=True
        )

        assert result.exit_code == 1, result.output
        assert "Logged in" not in result.output
        assert support.PREFERENCES_NOT_WRITTEN in result.flat_stderr
        assert (
            "It is now the active credential, so commands run as this login."
            in result.flat_stderr
        )
        assert seed.active() == ActiveCredential(
            base_url=support.BASE_URL, client_id=CLIENT_ID
        )

    def test_an_inactive_credential_is_activated_all_the_same(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        result = support.relogin_whose_preferences_write_fails(
            sbplus, seed, browser, active=False
        )

        assert result.exit_code == 1, result.output
        assert support.PREFERENCES_NOT_WRITTEN in result.flat_stderr
        assert "It is now the active credential" in result.flat_stderr
        assert seed.active() == ActiveCredential(
            base_url=support.BASE_URL, client_id=CLIENT_ID
        )

    def test_a_failed_activation_is_reported_as_itself_with_the_command_that_activates_it(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given the preferences write and the activation after it both fail
        seed.credential("sand", base_url=support.BASE_URL, active=False)
        when(tempfile).mkstemp(...).thenCallOriginalImplementation().thenRaise(
            support.READ_ONLY
        ).thenRaise(support.READ_ONLY).thenCallOriginalImplementation()

        result = support.run_login(sbplus, browser, *support.CUSTOM_LOGIN, input="\n")

        # Then each failure is reported as itself, the second with a command
        # that activates this credential
        assert result.exit_code == 1, result.output
        assert support.PREFERENCES_NOT_WRITTEN in result.flat_stderr
        assert "It is now the active credential" not in result.flat_stderr
        assert (
            f"Saved {support.CUSTOM_LABEL}, but could not make it the active credential:"
            " [Errno 30] Read-only file system. Run 'sbplus auth use"
            " auth.example.com' to activate it." in result.flat_stderr
        )
        assert seed.active() is None
        activated = sbplus("auth", "use", "auth.example.com")
        assert activated.exit_code == 0, activated.output
        assert seed.active() == ActiveCredential(
            base_url=support.BASE_URL, client_id=CLIENT_ID
        )

    def test_list_and_status_describe_the_new_login(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        support.relogin_whose_preferences_write_fails(
            sbplus, seed, browser, active=True
        )

        listed = sbplus("auth", "list")
        status = sbplus("auth", "status")

        assert listed.output.split() == ["*", "auth.example.com"]
        assert f"{support.CUSTOM_LABEL}" in status.output
        assert "Status: VALID" in status.output

    @pytest.mark.parametrize(
        "command",
        [
            pytest.param(("orders", "cancel", "ord-1", "--portfolio", "P1"), id="data"),
            pytest.param(("auth", "status"), id="status"),
            pytest.param(("auth", "refresh"), id="refresh"),
        ],
    )
    def test_the_old_environment_is_a_selector_conflict(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        command: tuple[str, ...],
    ) -> None:
        support.relogin_whose_preferences_write_fails(
            sbplus, seed, browser, active=True
        )
        sent_before = len(broker.requests)

        result = sbplus("--env", "sand", *command)

        assert result.exit_code == 2, result.output
        assert (
            selector_conflict(support.CUSTOM_LABEL, support.CUSTOM_AUTH, SAND_AUTH_BASE)
            in result.flat_stderr
        )
        assert len(broker.requests) == sent_before

    def test_its_old_environment_is_free_for_another_credential(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        support.relogin_whose_preferences_write_fails(
            sbplus, seed, browser, active=True
        )

        result = support.run_login(
            sbplus,
            browser,
            "--client-id",
            "other-client",
            "--client-secret",
            CLIENT_SECRET,
            "auth",
            "login",
            "--env",
            "sand",
        )

        assert result.exit_code == 0, result.output
        assert f"Logged in as sand (other-client @ {support.SAND_BASE})" in result.flat
        listed = sbplus("auth", "list")
        assert sorted(listed.output.split()) == ["*", "auth.example.com", "sand"]

    def test_a_logout_of_the_new_login_keeps_its_old_environment_free(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given the custom login whose preferences write failed, and another
        # credential that has since taken sand
        support.relogin_whose_preferences_write_fails(
            sbplus, seed, browser, active=True
        )
        other = support.run_login(
            sbplus,
            browser,
            "--client-id",
            "other-client",
            "--client-secret",
            CLIENT_SECRET,
            "auth",
            "login",
            "--env",
            "sand",
        )
        assert other.exit_code == 0, other.output

        # When the custom login logs out
        result = sbplus("auth", "logout", "auth.example.com")

        # Then its configuration still describes the custom login, so the
        # sand preferences it superseded do not come back as a second sand
        assert result.exit_code == 0, result.output
        kept = seed.stored_prefs()[support.ACCOUNT_KEY]
        assert (kept["environment"], kept["alias"]) == (None, "auth.example.com")
        assert sbplus("auth", "list").output.split() == ["*", "sand"]
        assert "other-client" in sbplus("auth", "status", "sand").output


class TestALogoutOverlappingANewerLogin:
    """A logout removes only the row it read; a newer login keeps its own."""

    def test_a_login_at_another_server_after_the_logout_read_is_kept(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Given the sand credential is logged in again at a custom server,
        # with its preferences, right after the logout read its row
        sand = seed.credential("sand", active=False)

        def custom_login(_: FileTokenCache) -> None:
            seed.custom_server(
                support.CUSTOM_AUTH, base_url=support.SAND_BASE, active=False
            )

        after_first_row_read(seed.cache_dir, custom_login, sand.key)

        # When sand is logged out
        result = sbplus("auth", "logout", "sand")

        # Then the custom login keeps its row and its own preferences, and
        # the logout says so rather than reporting the credential removed
        assert result.exit_code == 0, result.output
        assert "its tokens were kept" in result.flat_stderr
        assert "Logged out" not in result.output
        kept = seed.token(sand)
        assert kept is not None
        assert kept.issuer == support.CUSTOM_AUTH
        prefs = seed.stored_prefs()[sand.key]
        assert (prefs["environment"], prefs["alias"]) == (None, "auth.example.com")

    def test_a_newer_login_with_the_same_access_token_is_kept(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Given the login that lands after the logout read happens to carry
        # the same access token, at another server
        sand = seed.credential("sand", active=False)

        def custom_login(_: FileTokenCache) -> None:
            seed.custom_server(
                support.CUSTOM_AUTH,
                base_url=support.SAND_BASE,
                active=False,
                access_token=sand.access_token,
            )

        after_first_row_read(seed.cache_dir, custom_login, sand.key)

        # When sand is logged out
        result = sbplus("auth", "logout", "sand")

        # Then the newer row is still told apart from the one read, and kept
        assert result.exit_code == 0, result.output
        assert "its tokens were kept" in result.flat_stderr
        kept = seed.token(sand)
        assert kept is not None
        assert kept.issuer == support.CUSTOM_AUTH
        assert seed.stored_prefs()[sand.key]["environment"] is None

    def test_logout_all_keeps_the_pointer_of_a_kept_login(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Given a newer login that is made active right after logout --all
        # read the credential's row
        sand = seed.credential("sand", active=False)

        def custom_login(_: FileTokenCache) -> None:
            seed.custom_server(
                support.CUSTOM_AUTH, base_url=support.SAND_BASE, active=True
            )

        after_first_row_read(seed.cache_dir, custom_login, sand.key)

        # When every credential is logged out
        result = sbplus("auth", "logout", "--all")

        # Then the kept login stays active, and the summary says some were kept
        assert result.exit_code == 0, result.output
        assert "Logged out of all credentials" not in result.output
        assert "its tokens were kept" in result.flat_stderr
        assert seed.token(sand) is not None
        assert seed.active() == ActiveCredential(
            base_url=support.SAND_BASE, client_id=CLIENT_ID
        )
