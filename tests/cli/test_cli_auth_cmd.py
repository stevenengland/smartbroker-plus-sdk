"""Behavioral tests for the ``sbplus auth`` commands.

Every test runs ``sbplus`` through its public entry point against a seeded
cache directory and the fake broker. Logins that reach the browser step
request the ``browser`` fixture and pass its ``redirect_uri``; a test that
does not request it also proves the browser never opened.
"""

from __future__ import annotations

import tempfile

import httpx
import pytest
from mockito import when

import smartbroker_plus_sdk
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
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

import tests.cli._auth_cmd_support as support


class TestAuthStatusHelp:
    def test_auth_help(self, sbplus: Sbplus) -> None:
        result = sbplus("auth", "--help")
        assert result.exit_code == 0
        assert "login" in result.output
        assert "logout" in result.output
        assert "status" in result.output

    def test_auth_login_help(self, sbplus: Sbplus) -> None:
        result = sbplus("auth", "login", "--help")
        assert result.exit_code == 0
        assert "--manual" in result.output

    def test_auth_logout_help(self, sbplus: Sbplus) -> None:
        result = sbplus("auth", "logout", "--help")
        assert result.exit_code == 0
        assert "--all" in result.output

    def test_auth_status_help(self, sbplus: Sbplus) -> None:
        result = sbplus("auth", "status", "--help")
        assert result.exit_code == 0
        assert "--all" in result.output


class TestAuthStatus:
    def test_status_shows_not_logged_in_without_cache(self, sbplus: Sbplus) -> None:
        result = sbplus("auth", "status")
        assert result.exit_code == 0
        assert "NOT_LOGGED_IN" in result.output

    def test_status_shows_account_when_logged_in(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("sand", base_url=support.BASE_URL)
        result = sbplus("auth", "status")
        assert result.exit_code == 0
        assert CLIENT_ID in result.output
        assert "VALID" in result.output

    def test_status_all_shows_table(self, sbplus: Sbplus, seed: Seeder) -> None:
        support.unconfigured(seed)
        result = sbplus("auth", "status", "--all")
        assert result.exit_code == 0
        assert support.ACCOUNT_KEY in result.output

    @pytest.mark.parametrize(
        "argv",
        [
            pytest.param(("auth", "status"), id="text"),
            pytest.param(("-o", "json", "auth", "status"), id="json"),
            pytest.param(("auth", "status", "--all"), id="all"),
            pytest.param(("-o", "json", "auth", "status", "--all"), id="all-json"),
        ],
    )
    def test_status_never_prints_a_token_or_the_client_secret(
        self, sbplus: Sbplus, seed: Seeder, argv: tuple[str, ...]
    ) -> None:
        # Given a cached credential carrying a token pair and a client secret
        seed.credential(
            "sand",
            base_url=support.BASE_URL,
            client_secret=support.STATUS_SECRET,
            access_token=support.STATUS_ACCESS_TOKEN,
            refresh_token=support.STATUS_REFRESH_TOKEN,
        )

        # When its status is reported
        result = sbplus(*argv)

        # Then the credential is reported, without any of its secrets
        assert result.exit_code == 0, result.output
        assert "VALID" in result.output
        for secret in (
            support.STATUS_ACCESS_TOKEN,
            support.STATUS_REFRESH_TOKEN,
            support.STATUS_SECRET,
        ):
            assert secret not in result.output


class TestAuthLogout:
    def test_logout_calls_server_side_revoke(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        cred = support.revocable(seed)

        result = sbplus("auth", "logout")

        assert result.exit_code == 0, result.output
        revokes = broker.oauth.logout_requests
        assert len(revokes) == 1, revokes
        revoke = revokes[0]
        form = form_of(revoke)
        assert form["client_secret"] == support.CACHED_SECRET
        assert form["refresh_token"] == cred.refresh_token

    def test_logout_still_clears_cache_when_server_revoke_fails(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        cred = support.revocable(seed)
        broker.oauth.logout_status = 503

        result = sbplus("auth", "logout")

        assert result.exit_code == 0
        assert support.NOT_REVOKED in result.stderr
        assert seed.token(cred) is None
        assert seed.active() is None

    def test_logout_removes_cache_entry(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # A credential with no stored server cannot be revoked, only removed
        cred = support.unconfigured(seed)

        result = sbplus("auth", "logout")

        assert result.exit_code == 0
        assert seed.token(cred) is None
        assert broker.requests == []

    def test_logout_no_account_exits_with_error(
        self, sbplus: Sbplus, broker: FakeBroker
    ) -> None:
        result = sbplus("auth", "logout")
        assert result.exit_code == 1
        assert "No active credential to log out of" in result.output
        assert broker.requests == []

    def test_logout_refuses_login_globals(
        self, sbplus: Sbplus, broker: FakeBroker
    ) -> None:
        result = sbplus(
            "--base-url", support.BASE_URL, "--client-id", CLIENT_ID, "auth", "logout"
        )
        assert result.exit_code != 0
        assert broker.requests == []

    @pytest.mark.parametrize(
        "fault",
        [
            pytest.param({"status": 500}, id="server-error"),
            pytest.param({"raises": httpx.ConnectError("refused")}, id="refused"),
        ],
    )
    def test_logout_server_errors_are_suppressed(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        fault: dict[str, object],
    ) -> None:
        cred = support.revocable(seed)
        if "raises" in fault:
            broker.on(
                "POST", support.SAND_LOGOUT_PATH, raises=httpx.ConnectError("refused")
            )
        else:
            broker.on("POST", support.SAND_LOGOUT_PATH, status=500)

        result = sbplus("auth", "logout")

        assert result.exit_code == 0
        assert support.NOT_REVOKED in result.stderr
        assert seed.token(cred) is None


class TestAuthLogin:
    def test_a_login_that_cannot_write_the_cache_fails_and_says_why(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a cache directory every store write fails on, as on a read-only mount
        when(tempfile).mkstemp(...).thenRaise(support.READ_ONLY)

        # When a login completes its exchange
        result = support.run_login(sbplus, browser, *support.flagged_sand_login())

        # Then the write failure is reported rather than swallowed
        assert result.exit_code == 1, result.output
        assert "Error: [Errno 30] Read-only file system" in result.stderr
        assert "Logged in" not in result.output
        assert support.grants(broker) == ["authorization_code"]
        assert seed.cached_keys() == []
        assert seed.active() is None
        assert seed.stored_prefs() == {}

    def test_a_preferences_write_that_fails_fails_the_login(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        """Unlike the migration a read triggers, an explicit save never swallows."""
        # Given only the second store write fails: a login writes the token
        # first, then the preferences row, then the active pointer
        when(tempfile).mkstemp(...).thenCallOriginalImplementation().thenRaise(
            support.READ_ONLY
        ).thenCallOriginalImplementation()

        # When a login completes its exchange
        result = support.run_login(sbplus, browser, *support.flagged_sand_login())

        # Then it fails at the preferences write, saying the login was saved,
        # and still activates it: the saved login names its own server
        assert result.exit_code == 1, result.output
        assert "Logged in" not in result.output
        assert (
            f"Saved sand ({CLIENT_ID} @ {support.BASE_URL}), but could not write its"
            " preferences: [Errno 30] Read-only file system." in result.flat_stderr
        )
        assert "It is now the active credential" in result.flat_stderr
        assert seed.cached_keys() == [support.ACCOUNT_KEY]
        assert seed.stored_prefs() == {}
        assert seed.active() == ActiveCredential(
            base_url=support.BASE_URL, client_id=CLIENT_ID
        )

    def test_login_saves_token_and_prints_success(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        result = support.run_login(sbplus, browser, *support.flagged_sand_login())

        assert result.exit_code == 0, result.output
        assert "Logged in" in result.output
        assert seed.cached_keys() == [support.ACCOUNT_KEY]
        cached = FileTokenCache(seed.cache_dir).load(support.ACCOUNT_KEY)
        assert cached is not None
        assert cached.access_token == broker.oauth.latest.access_token
        active = seed.active()
        assert active is not None
        assert (active.base_url, active.client_id) == (support.BASE_URL, CLIENT_ID)

    def test_a_refused_authorization_exits_nonzero_and_caches_nothing(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        browser.error("access_denied")

        result = support.run_login(sbplus, browser, *support.flagged_sand_login())

        assert result.exit_code != 0
        assert broker.oauth.token_requests == []
        assert seed.cached_keys() == []
        assert seed.active() is None

    def test_login_hands_sand_auth_url_to_browser_opener(
        self, sbplus: Sbplus, browser: FakeBrowser
    ) -> None:
        result = support.run_login(sbplus, browser, *support.flagged_sand_login())

        assert result.exit_code == 0, result.output
        assert len(browser.opened) == 1
        assert browser.opened[0].startswith(support.SAND_AUTH_PREFIX)

    def test_login_env_before_subcommand_also_works(
        self, sbplus: Sbplus, browser: FakeBrowser
    ) -> None:
        """Root-level --env also reaches the login command."""
        result = support.run_login(
            sbplus,
            browser,
            "--base-url",
            support.BASE_URL,
            "--client-id",
            CLIENT_ID,
            "--client-secret",
            CLIENT_SECRET,
            "--env",
            "sand",
            "auth",
            "login",
        )

        assert result.exit_code == 0, result.output
        assert browser.opened[0].startswith(support.SAND_AUTH_PREFIX)

    def test_login_subcommand_env_overrides_root_env(
        self, sbplus: Sbplus, browser: FakeBrowser
    ) -> None:
        """Subcommand --env prod overrides root --env sand."""
        result = support.run_login(
            sbplus,
            browser,
            "--base-url",
            support.BASE_URL,
            "--client-id",
            CLIENT_ID,
            "--client-secret",
            CLIENT_SECRET,
            "--env",
            "sand",
            "auth",
            "login",
            "--env",
            "prod",
        )

        assert result.exit_code == 0, result.output
        assert len(browser.opened) == 1
        assert browser.opened[0].startswith(support.PROD_AUTH_PREFIX)

    def test_standard_mode_prompts_for_env_and_defaults_to_prod(
        self, sbplus: Sbplus, browser: FakeBrowser
    ) -> None:
        """Without --base-url or --auth-base-url, empty input picks prod."""
        result = support.run_login(
            sbplus,
            browser,
            "--client-id",
            CLIENT_ID,
            "--client-secret",
            CLIENT_SECRET,
            "auth",
            "login",
            input="\ny\n\n",
        )

        assert result.exit_code == 0, result.output
        assert "Environment [sand/prod]" in result.output
        assert browser.opened[0].startswith(support.PROD_AUTH_PREFIX)

    def test_standard_mode_saves_pref_with_environment(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser
    ) -> None:
        result = support.run_login(
            sbplus,
            browser,
            "--client-id",
            CLIENT_ID,
            "--client-secret",
            CLIENT_SECRET,
            "auth",
            "login",
            input="prod\ny\n\n",
        )

        assert result.exit_code == 0, result.output
        prefs = list(seed.stored_prefs().values())
        assert len(prefs) == 1, prefs
        pref = prefs[0]
        assert pref["environment"] == "prod"
        assert pref["auth_base_override"] is None

    def test_custom_mode_skips_env_prompt_and_saves_pref(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser
    ) -> None:
        auth_base = "https://sso.example.com/realms/myapp"

        result = support.run_login(
            sbplus,
            browser,
            "--base-url",
            support.BASE_URL,
            "--client-id",
            CLIENT_ID,
            "--client-secret",
            CLIENT_SECRET,
            "--auth-base-url",
            auth_base,
            "auth",
            "login",
        )

        assert result.exit_code == 0, result.output
        assert "Environment" not in result.output
        pref = seed.stored_prefs()[support.ACCOUNT_KEY]
        assert pref["environment"] is None
        assert pref["auth_base_override"] == auth_base
        assert browser.opened[0].startswith(auth_base)

    def test_consent_prompt_shown_on_first_login(
        self, sbplus: Sbplus, browser: FakeBrowser
    ) -> None:
        result = support.run_login(sbplus, browser, *support.flagged_sand_login())

        assert result.exit_code == 0, result.output
        assert "tokens.json" in result.output

    def test_login_aborts_when_consent_declined(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        result = support.run_login(
            sbplus, None, *support.flagged_sand_login(), input="n\n"
        )

        assert result.exit_code != 0
        assert broker.requests == []
        assert seed.cached_keys() == []
        assert seed.active() is None
        assert seed.stored_prefs() == {}

    def test_relogin_skips_consent_prompt(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser
    ) -> None:
        """Re-login (cache already present) does not show consent prompt."""
        support.unconfigured(seed)

        result = support.run_login(
            sbplus, browser, *support.flagged_sand_login(), input="\n"
        )

        assert result.exit_code == 0, result.output
        assert "tokens.json" not in result.output

    def test_login_invalid_env_on_subcommand_raises_bad_parameter(
        self, sbplus: Sbplus, broker: FakeBroker
    ) -> None:
        result = sbplus(
            "--base-url",
            support.BASE_URL,
            "--client-id",
            CLIENT_ID,
            "--client-secret",
            CLIENT_SECRET,
            "auth",
            "login",
            "--env",
            "xxx",
        )

        assert result.exit_code != 0
        assert "sand" in result.output
        assert "prod" in result.output
        assert broker.requests == []

    def test_login_invalid_env_raises_bad_parameter(
        self, sbplus: Sbplus, broker: FakeBroker
    ) -> None:
        result = sbplus(
            "--base-url",
            support.BASE_URL,
            "--client-id",
            CLIENT_ID,
            "--client-secret",
            CLIENT_SECRET,
            "--env",
            "xxx",
            "auth",
            "login",
        )

        assert result.exit_code != 0
        assert "sand" in result.output
        assert "prod" in result.output
        assert broker.requests == []

    def test_login_client_secret_from_env_skips_prompt(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        result = support.run_login(
            sbplus,
            browser,
            "--base-url",
            support.BASE_URL,
            "--client-id",
            CLIENT_ID,
            "auth",
            "login",
            "--env",
            "sand",
            tty=True,
            env={"SMARTBROKER_CLIENT_SECRET": support.ENV_SECRET},
        )

        assert result.exit_code == 0, result.output
        assert support.SECRET_PROMPT not in result.output
        assert broker.oauth.forms()[-1]["client_secret"] == support.ENV_SECRET
        cached = FileTokenCache(seed.cache_dir).load(support.ACCOUNT_KEY)
        assert cached is not None
        assert cached.client_secret == support.ENV_SECRET


class TestAuthList:
    def test_list_shows_star_prefix_for_active_credential(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        """Active credential is prefixed with '* '; others with '  '."""
        second = support.unconfigured(seed, "http://other.example.com", "other-client")
        support.unconfigured(seed)
        assert second.key != support.ACCOUNT_KEY

        result = sbplus("auth", "list")

        assert result.exit_code == 0
        lines = [line for line in result.output.splitlines() if line.strip()]
        active_lines = [line for line in lines if line.startswith("* ")]
        inactive_lines = [line for line in lines if line.startswith("  ")]
        assert len(active_lines) == 1
        assert support.ACCOUNT_KEY in active_lines[0]
        assert len(inactive_lines) == 1
        assert second.key in inactive_lines[0]

    def test_list_no_active_account_all_get_space_prefix(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.without_prefs(support.BASE_URL, active=False)

        result = sbplus("auth", "list")

        assert result.exit_code == 0
        lines = [line for line in result.output.splitlines() if line.strip()]
        assert lines
        assert all(line.startswith("  ") for line in lines)

    def test_list_shows_alias_for_custom_account(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.custom_server(
            "https://sso.example.com/realms/myapp",
            base_url=support.BASE_URL,
            alias="my-broker",
        )

        result = sbplus("auth", "list")

        assert result.exit_code == 0
        assert "my-broker" in result.output

    def test_list_shows_backfilled_alias_for_custom_account_without_alias(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        """auth list shows the alias lazy migration backfilled onto a legacy row.

        The row is persisted with ``alias=None``; reading it migrates it to
        the alias derived from the cache key's base URL. Listing the
        pre-migration hostname would name something ``auth use`` cannot
        resolve.
        """
        cred = support.legacy_custom(seed)

        result = sbplus("auth", "list")

        assert result.exit_code == 0
        assert "api.example.com" in result.stdout
        assert seed.stored_prefs()[cred.key]["alias"] == "api.example.com"


class TestAuthLoginPicker:
    def test_picker_shown_with_heading_and_add_new_when_accounts_cached(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        """Cached credentials → 'Accounts:' heading, numbered entries, 'Add new'."""
        support.legacy_custom(seed)

        # pick Add new (entry 2); the environment answer then fails validation
        result = sbplus("auth", "login", input="2\ny\n")

        assert "Accounts:" in result.output
        assert "[1]" in result.output
        assert "[2] Add new" in result.output

    def test_picker_shows_active_marker_on_active_credential(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        support.legacy_custom(seed, active=True)

        result = sbplus("auth", "login", input="2\ny\n")

        assert "* [1]" in result.output

    def test_zero_cached_accounts_skips_picker_enters_onboarding(
        self, sbplus: Sbplus, browser: FakeBrowser
    ) -> None:
        # no credentials cached → onboarding: env prompt, consent, alias
        result = support.run_login(
            sbplus,
            browser,
            "--client-id",
            CLIENT_ID,
            "--client-secret",
            CLIENT_SECRET,
            "auth",
            "login",
            input="prod\ny\n\n",
        )

        assert result.exit_code == 0, result.output
        assert "Accounts:" not in result.output

    def test_picker_activates_existing_account_without_pkce_when_tokens_valid(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        support.custom(seed, active=False)

        result = sbplus("auth", "login", input="1\n")

        assert result.exit_code == 0, result.output
        active = seed.active()
        assert active is not None
        assert active.client_id == CLIENT_ID
        assert broker.requests == []

    def test_picker_activates_silently_when_token_stale_but_refresh_succeeds(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        """US8: expired token + successful refresh → silent activation, no PKCE."""
        cred = support.custom(seed, active=False, token=EXPIRED)

        result = sbplus("auth", "login", input="1\n")

        assert result.exit_code == 0, result.output
        active = seed.active()
        assert active is not None
        assert active.client_id == CLIENT_ID
        assert support.grants(broker) == ["refresh_token"]
        stored = seed.token(cred)
        assert stored is not None
        assert stored.access_token == broker.oauth.latest.access_token

    def test_picker_triggers_pkce_silently_when_refresh_fails(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        support.custom(seed, active=False, token=EXPIRED)
        broker.oauth.reject_refresh()

        result = support.run_login(sbplus, browser, "auth", "login", input="1\n")

        assert result.exit_code == 0, result.output
        assert support.grants(broker) == ["refresh_token", "authorization_code"]
        assert browser.opened[0].startswith(support.CUSTOM_AUTH)

    def test_add_new_then_sand_redirects_to_existing_sand_account(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        """US3: interactive 'Add new → sand' redirects to the existing sand entry."""
        seed.credential("sand", client_id="sand-client")

        result = sbplus("auth", "login", input="2\nsand\n")

        assert result.exit_code == 0, result.output
        assert "sand already configured" in result.output
        active = seed.active()
        assert active is not None
        assert active.client_id == "sand-client"
        assert broker.requests == []

    def test_env_sand_with_existing_sand_account_activates_and_prints_message(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("sand", client_id="sand-client", active=False)

        result = sbplus("auth", "login", "--env", "sand")

        assert result.exit_code == 0, result.output
        assert "sand already configured" in result.output
        active = seed.active()
        assert active is not None
        assert active.client_id == "sand-client"

    def test_env_flag_with_new_client_id_for_existing_env_prompts_replace(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        """A new client id for an existing env → replace prompt; N aborts."""
        existing = seed.credential("sand", client_id="sand-client")

        result = sbplus(
            "--base-url",
            support.SAND_BASE,
            "--client-id",
            "different-client",
            "--client-secret",
            CLIENT_SECRET,
            "auth",
            "login",
            "--env",
            "sand",
            input="N\n",
        )

        assert result.exit_code != 0
        assert "Replace credentials" in result.output
        assert "Aborted" in result.output
        assert seed.cached_keys() == [existing.key]
        assert broker.requests == []

    def test_env_flag_with_new_client_id_replace_yes_proceeds(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser
    ) -> None:
        """replace Y → proceeds with PKCE for the new credential."""
        existing = seed.credential("sand", client_id="sand-client")

        result = support.run_login(
            sbplus,
            browser,
            "--base-url",
            support.SAND_BASE,
            "--client-id",
            "different-client",
            "--client-secret",
            CLIENT_SECRET,
            "auth",
            "login",
            "--env",
            "sand",
            input="y\ny\n\n",  # confirm replace, consent, accept default alias
        )

        assert result.exit_code == 0, result.output
        new_key = f"{support.SAND_BASE}|different-client"
        assert seed.cached_keys() == [new_key]
        assert existing.key not in seed.stored_prefs()
        assert seed.stored_prefs()[new_key]["alias"] == "sand"

    def test_add_new_custom_account_prompts_alias_and_stores_it(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser
    ) -> None:
        result = support.run_login(
            sbplus,
            browser,
            "--auth-base-url",
            "https://sso.example.com/realms/myapp",
            "--base-url",
            support.BASE_URL,
            "--client-id",
            CLIENT_ID,
            "--client-secret",
            CLIENT_SECRET,
            "auth",
            "login",
            input="y\nmy-label\n",  # consent first, then alias label
        )

        assert result.exit_code == 0, result.output
        assert "Alias" in result.output
        assert seed.stored_prefs()[support.ACCOUNT_KEY]["alias"] == "my-label"

    def test_credential_entry_not_exported_from_public_surface(self) -> None:
        """CredentialEntry not in smartbroker_plus_sdk public namespace."""
        assert not hasattr(smartbroker_plus_sdk, "CredentialEntry")


_AUTH_USE_ZERO_MSG = "No credentials to switch to. Run 'sbplus auth login' first."


class TestCliAuthUseEmptyCache:
    """``sbplus auth use`` against an empty cache exits 2 with the remedy."""

    def test_empty_cache_exit_2(self, sbplus: Sbplus) -> None:
        result = sbplus("auth", "use", "any-key")
        assert result.exit_code == 2
        assert _AUTH_USE_ZERO_MSG in result.flat


class TestCliAuthUseAccountsNoActivePointer:
    """``sbplus auth use <alias>`` succeeds with credentials but no active
    pointer — the gate must not block this valid state."""

    def test_selects_credential_without_active_pointer(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        cred = seed.without_prefs(support.BASE_URL, active=False)
        seed.prefs_row(cred.key, None, "https://auth.example.com", "my-cred")

        result = sbplus("auth", "use", "my-cred")

        assert result.exit_code == 0, result.output
        active = seed.active()
        assert active is not None
        assert (active.base_url, active.client_id) == (support.BASE_URL, CLIENT_ID)


_PROD_LOGIN_ARGV = (
    "--base-url",
    support.BASE_URL,
    "--client-id",
    CLIENT_ID,
    "--client-secret",
    CLIENT_SECRET,
    "auth",
    "login",
    "--env",
    "prod",
)


class TestLoginRedirectUriDefaults:
    """The redirect URI a login advertises comes from the resolved environment,
    unless the caller states one explicitly.

    The environment defaults themselves are pinned in
    ``test_cli_oauth_browser.py::TestListenerFollowsTheRedirectUri``: on
    any machine by holding the registered ports, and end to end, where they
    are free, by binding them.
    """

    def _assert_advertised(
        self, result: CliResult, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        assert result.exit_code == 0, result.output
        assert browser.authorize_params()["redirect_uri"] == browser.redirect_uri
        assert broker.oauth.forms()[-1]["redirect_uri"] == browser.redirect_uri

    def test_an_explicit_redirect_uri_outranks_the_environment_default(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a production login that states its own redirect URI
        # When the browser flow is reached
        result = support.run_login(sbplus, browser, *_PROD_LOGIN_ARGV)

        # Then the stated URI wins over production's default
        self._assert_advertised(result, broker, browser)

    def test_the_redirect_uri_environment_variable_outranks_the_default(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a production login with the redirect URI set in the environment
        # When the browser flow is reached
        result = support.run_login(
            sbplus,
            None,
            *_PROD_LOGIN_ARGV,
            env={"SMARTBROKER_REDIRECT_URI": browser.redirect_uri},
        )

        # Then the environment-supplied URI wins over production's default
        self._assert_advertised(result, broker, browser)
