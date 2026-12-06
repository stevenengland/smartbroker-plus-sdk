"""Cached logins whose token row names no authorization server.

Rows earlier releases cached carry no issuer: they stay visible and removable,
and need one fresh login before they are used again.
"""

from __future__ import annotations

import time
from typing import Callable

import pytest

from smartbroker_plus_sdk import (
    ActiveCredential,
    CachedToken,
    Environment,
    FileTokenCache,
    IssuerBinding,
    TokenResponse,
    resolve_environment,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
)
from tests._seeding import (
    CLIENT_ID,
    CLIENT_SECRET,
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


class TestLegacyRowsWithoutAnIssuer:
    """v2/v3 rows stay readable and removable, and need a fresh login to be used."""

    @pytest.mark.parametrize(
        "token", [pytest.param(FRESH, id="fresh"), pytest.param(EXPIRED, id="expired")]
    )
    def test_a_targeted_login_runs_pkce_with_the_supplied_secret(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        token: TokenState,
    ) -> None:
        # Given a legacy sand row, as the sandbox login meets it
        legacy = support.legacy_sand(seed, token, active=False)

        # When it is logged in to by environment, with a supplied secret
        result = support.run_login(
            sbplus,
            browser,
            "--client-secret",
            CLIENT_SECRET,
            "auth",
            "login",
            "--env",
            "sand",
            input=None,
        )

        # Then it is neither reused nor refreshed: a fresh login replaces it
        assert result.exit_code == 0, result.output
        assert support.grants(broker) == ["authorization_code"]
        assert broker.oauth.forms()[0]["client_secret"] == CLIENT_SECRET
        assert browser.opened[0].startswith(support.SAND_AUTH_PREFIX)
        support.assert_rebound_to_sand(seed, legacy)

    @pytest.mark.parametrize(
        "token", [pytest.param(FRESH, id="fresh"), pytest.param(EXPIRED, id="expired")]
    )
    def test_a_picked_login_prompts_for_the_secret_instead_of_the_cached_one(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        token: TokenState,
    ) -> None:
        legacy = support.legacy_sand(seed, token, active=False)

        result = support.run_login(
            sbplus,
            browser,
            "auth",
            "login",
            input=f"1\n{support.TYPED_SECRET}\n",
            tty=True,
        )

        assert result.exit_code == 0, result.output
        assert support.SECRET_PROMPT in result.output
        assert (
            "was cached by an earlier release without its authorization server"
            in result.flat_stderr
        )
        assert support.grants(broker) == ["authorization_code"]
        assert broker.oauth.forms()[0]["client_secret"] == support.TYPED_SECRET
        support.assert_rebound_to_sand(seed, legacy)

    @pytest.mark.parametrize(
        "token", [pytest.param(FRESH, id="fresh"), pytest.param(EXPIRED, id="expired")]
    )
    def test_a_picked_login_names_the_server_before_it_asks_for_the_secret(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        token: TokenState,
    ) -> None:
        legacy = support.legacy_sand(seed, token, active=False)

        result = support.run_login(
            sbplus,
            browser,
            "auth",
            "login",
            input=f"1\n{support.TYPED_SECRET}\n",
            tty=True,
        )

        assert result.exit_code == 0, result.output
        named = result.flat.find(f"at the authorization server {support.SAND_AUTH_URL}")
        assert 0 <= named < result.flat.index(support.SECRET_PROMPT)
        support.assert_no_cached_material_sent(broker, legacy)

    def test_a_picked_custom_login_names_its_server_without_userinfo(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        legacy = seed.custom_server(
            support.CUSTOM_AUTH_WITH_USERINFO,
            base_url=support.BASE_URL,
            token=EXPIRED,
            active=False,
            client_secret=support.CACHED_SECRET,
            legacy=True,
        )

        result = support.run_login(
            sbplus,
            browser,
            "auth",
            "login",
            input=f"1\n{support.TYPED_SECRET}\n",
            tty=True,
        )

        named = result.flat.find(f"at the authorization server {support.CUSTOM_AUTH}")
        assert 0 <= named < result.flat.index(support.SECRET_PROMPT)
        assert support.USERINFO_PASSWORD not in result.output
        support.assert_no_cached_material_sent(broker, legacy)

    @pytest.mark.parametrize(
        "command",
        [
            pytest.param(("auth", "refresh"), id="refresh"),
            pytest.param(("orders", "cancel", "ord-1", "--portfolio", "P1"), id="data"),
        ],
    )
    def test_a_cached_oauth_use_stops_before_any_request(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, command: tuple[str, ...]
    ) -> None:
        support.legacy_sand(seed, EXPIRED, active=True)

        result = sbplus(*command)

        assert result.exit_code == 2, result.output
        assert support.NO_ISSUER in result.flat_stderr
        assert broker.requests == []

    @pytest.mark.parametrize(
        "argv", [pytest.param((), id="single"), pytest.param(("--all",), id="all")]
    )
    def test_logout_removes_it_and_says_how_to_end_its_session(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, argv: tuple[str, ...]
    ) -> None:
        legacy = support.legacy_sand(seed, FRESH, active=True)

        result = sbplus("auth", "logout", *argv)

        assert result.exit_code == 0, result.output
        assert broker.requests == []
        assert support.NOT_REVOKED not in result.stderr
        assert "Warning" not in result.stderr
        assert (
            f"{support.LEGACY_SAND_LABEL} {support.REMOVED_LOCALLY}"
            f" {support.MAY_STILL_BE_OPEN}" in result.flat_stderr
        )
        assert support.recovery_login(result) == [
            "sbplus",
            "auth",
            "login",
            "--env",
            "sand",
        ]
        assert seed.token(legacy) is None
        assert seed.active() is None

    def test_logout_conditions_its_recovery_on_the_server_the_old_login_used(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Given a legacy sand login whose preferences an interrupted
        # re-login left describing another authorization server
        legacy = support.legacy_sand(seed, FRESH, active=True)
        seed.prefs_row(legacy.key, None, support.CUSTOM_AUTH, "sand")

        result = sbplus("auth", "logout")

        # Then the note names the login those preferences give, and says it
        # ends the old session only at the server the old login used
        assert result.exit_code == 0, result.output
        assert broker.requests == []
        assert support.recovery_login(result) == [
            "sbplus",
            "--auth-base-url",
            support.CUSTOM_AUTH,
            "auth",
            "login",
        ]

    def test_logout_all_still_ends_the_session_of_a_bound_login_beside_it(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        legacy = support.legacy_sand(seed, FRESH, active=True)
        bound = support.custom(seed, active=False)

        result = sbplus("auth", "logout", "--all")

        assert result.exit_code == 0, result.output
        assert support.oauth_hosts(broker) == [support.CUSTOM_AUTH_HOST]
        assert support.MAY_STILL_BE_OPEN in result.flat_stderr
        assert seed.token(legacy) is None
        assert seed.token(bound) is None

    def test_the_recovery_its_logout_names_ends_a_session_at_its_server(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a legacy sand login that a logout removed locally
        support.legacy_sand(seed, FRESH, active=True)
        named = support.recovery_login(sbplus("auth", "logout"))

        # When the login it names is run through the browser, then a logout
        login = support.run_login(
            sbplus,
            browser,
            *named[1:],
            input=f"sand-client\n{support.TYPED_SECRET}\ny\n\n",
            tty=True,
        )
        logout = sbplus("auth", "logout")

        # Then that logout reaches sand's authorization server
        assert login.exit_code == 0, login.output
        assert logout.exit_code == 0, logout.output
        assert support.MAY_STILL_BE_OPEN not in logout.flat_stderr
        assert [
            (request.url.host, request.url.path)
            for request in broker.oauth.logout_requests
        ] == [(support.SAND_AUTH_HOST, support.SAND_LOGOUT_PATH)]

    def test_its_reserved_alias_names_it_beside_a_bound_login_at_its_api(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Given the legacy sand credential, then a bound custom login of
        # another client at sand's API URL, with an alias of its own
        legacy = support.legacy_sand(seed, FRESH, active=False)
        custom = seed.custom_server(
            support.CUSTOM_AUTH,
            base_url=support.SAND_BASE,
            client_id="other-client",
            alias="mine",
            active=False,
        )

        # When sand is logged out by its reserved alias
        result = sbplus("auth", "logout", "sand")

        # Then the legacy sand credential is the one removed
        assert result.exit_code == 0, result.output
        assert broker.requests == []
        assert seed.token(legacy) is None
        assert seed.token(custom) is not None

    @pytest.mark.parametrize(
        "token", [pytest.param(FRESH, id="fresh"), pytest.param(EXPIRED, id="expired")]
    )
    def test_status_describes_it_as_needing_a_login(
        self, sbplus: Sbplus, seed: Seeder, token: TokenState
    ) -> None:
        support.legacy_sand(seed, token, active=True)

        result = sbplus("auth", "status")
        table = sbplus("auth", "status", "--all")

        assert result.exit_code == 0, result.output
        assert support.LEGACY_SAND_LABEL in result.output
        assert "Status: LOGIN REQUIRED" in result.output
        assert "Log in to it again with 'sbplus auth login --env sand'" in result.flat
        assert "VALID" not in result.output
        assert "refresh available" not in result.output
        assert "LOGIN REQUIRED" in table.output
        assert "refresh available" not in table.output

    def test_a_differing_secret_is_not_advised_into_a_rotation(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        support.legacy_sand(seed, EXPIRED, active=True)

        result = sbplus("--client-secret", support.TYPED_SECRET, "auth", "refresh")

        assert result.exit_code == 2, result.output
        assert (
            "Drop --client-secret or unset SMARTBROKER_CLIENT_SECRET"
            in result.flat_stderr
        )
        assert "--rotate-client-secret" not in result.output
        assert broker.requests == []

    def test_a_picked_row_whose_environment_this_version_lacks_names_a_working_login(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Given a valid row an earlier release cached, whose preferences name
        # an environment this version does not know
        legacy = support.legacy_sand(seed, FRESH, active=False)
        seed.prefs_row(legacy.key, "staging", None, "sand")

        # When it is picked from the login list
        result = sbplus("auth", "login", input="1\n")

        # Then nothing is sent or activated, and the login named reaches it
        assert result.exit_code == 2, result.output
        assert broker.requests == []
        assert seed.active() is None
        assert support.named_login(result) == [
            "sbplus",
            "--base-url",
            legacy.base_url,
            "--client-id",
            legacy.client_id,
            "auth",
            "login",
        ]


class TestCredentialWithoutAStoredServer:
    """A credential with no stored authorization server is never sent to a
    guessed one; the CLI names what is missing instead."""

    def test_logout_removes_it_locally_without_a_request(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        cred = support.unconfigured(seed)

        result = sbplus("auth", "logout")

        assert result.exit_code == 0, result.output
        assert support.NOT_REVOKED not in result.stderr
        assert support.REMOVED_LOCALLY in result.flat_stderr
        assert support.MAY_STILL_BE_OPEN in result.flat_stderr
        assert support.recovery_login(result) == [
            "sbplus",
            "--base-url",
            support.BASE_URL,
            "--client-id",
            CLIENT_ID,
            "auth",
            "login",
        ]
        assert broker.requests == []
        assert seed.token(cred) is None

    def test_the_recovery_a_logout_all_names_for_a_custom_login_ends_its_session(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Given a custom-server login cached without its issuer, which a
        # logout of every credential removed along with its preferences
        seed.custom_server(
            support.CUSTOM_AUTH,
            base_url=support.BASE_URL,
            client_secret=support.CACHED_SECRET,
            legacy=True,
        )
        noted = sbplus("auth", "logout", "--all")
        named = support.recovery_login(noted)

        # When the login it names is run, answered with the client ID and
        # API URL the note shows, and is followed by a logout
        assert support.SHOWN_CUSTOM in noted.flat_stderr
        login = support.run_login(
            sbplus,
            browser,
            *named[1:],
            input=f"{support.BASE_URL}\n{CLIENT_ID}\n{support.TYPED_SECRET}\ny\n\n",
            tty=True,
        )
        logout = sbplus("auth", "logout")

        # Then that logout reaches the custom authorization server
        assert login.exit_code == 0, login.output
        assert logout.exit_code == 0, logout.output
        assert [request.url.host for request in broker.oauth.logout_requests] == [
            support.CUSTOM_AUTH_HOST
        ]

    @pytest.mark.parametrize(
        "command",
        [
            pytest.param(("auth", "refresh"), id="refresh"),
            pytest.param(("orders", "cancel", "ord-1", "--portfolio", "P1"), id="data"),
            pytest.param(("auth", "status"), id="status"),
        ],
    )
    def test_the_login_it_names_logs_this_credential_in(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        command: tuple[str, ...],
    ) -> None:
        # Given a cached pair without preferences, which the picker does not list
        cred = support.unconfigured(seed, token=EXPIRED)

        # When a command that needs its server names the login to run
        named = support.named_login(sbplus(*command))

        # Then that login, run as printed, logs this credential in at sand
        result = support.run_login(
            sbplus,
            browser,
            *named[1:],
            input=f"sand\n{support.TYPED_SECRET}\n\n",
            tty=True,
        )
        assert result.exit_code == 0, result.output
        assert support.token_grants(broker) == [
            (support.SAND_AUTH_HOST, "authorization_code", support.TYPED_SECRET)
        ]
        cached = seed.token(cred)
        assert cached is not None
        assert (cached.issuer, cached.client_secret) == (
            support.SAND_AUTH_URL,
            support.TYPED_SECRET,
        )
        assert seed.active() == ActiveCredential(
            base_url=support.BASE_URL, client_id=CLIENT_ID
        )


_PROD_ISSUER = resolve_environment(Environment.PROD).auth_url
_APP_RESPONSE = TokenResponse(
    access_token="access-app",
    refresh_token="refresh-app",
    expires_in=300,
    token_type="Bearer",
)


def _mismatched_by_factory() -> CachedToken:
    return CachedToken.from_token_response(
        _APP_RESPONSE,
        client_secret=CLIENT_SECRET,
        binding=IssuerBinding(_PROD_ISSUER, environment="sand", alias="app"),
    )


def _mismatched_by_constructor() -> CachedToken:
    return CachedToken(
        access_token=_APP_RESPONSE.access_token,
        refresh_token=_APP_RESPONSE.refresh_token or "",
        expires_at=time.time() + _APP_RESPONSE.expires_in,
        client_secret=CLIENT_SECRET,
        issuer=_PROD_ISSUER,
        environment="sand",
        alias="app",
    )


class TestRowWhoseEnvironmentDoesNotDeclareItsIssuer:
    """A row naming an environment that does not resolve to its issuer binds
    nothing, however the application built it."""

    @pytest.mark.parametrize(
        "build",
        [
            pytest.param(_mismatched_by_factory, id="factory"),
            pytest.param(_mismatched_by_constructor, id="constructor"),
        ],
    )
    def test_logout_removes_it_locally_and_says_how_to_end_its_session(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        build: Callable[[], CachedToken],
    ) -> None:
        # Given a row an application wrote with sand's name but prod's issuer
        FileTokenCache(seed.cache_dir).save(support.ACCOUNT_KEY, build())

        # When every cached login is logged out
        result = sbplus("auth", "logout", "--all")

        # Then it is read as a login that records no authorization server
        assert result.exit_code == 0, result.output
        assert broker.requests == []
        assert support.REMOVED_LOCALLY in result.flat_stderr
        assert support.MAY_STILL_BE_OPEN in result.flat_stderr
        assert seed.cached_keys() == []
