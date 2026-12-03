"""Cached logins whose token row names no authorization server.

Rows earlier releases cached carry no issuer: they stay visible and removable,
and need one fresh login before they are used again.
"""

from __future__ import annotations


import pytest

from smartbroker_plus_sdk import (
    ActiveCredential,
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

    def test_logout_removes_it_without_a_revocation(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        legacy = support.legacy_sand(seed, FRESH, active=True)

        result = sbplus("auth", "logout")

        assert result.exit_code == 0, result.output
        assert broker.requests == []
        assert support.NOT_REVOKED not in result.stderr
        assert (
            f"{support.LEGACY_SAND_LABEL} {support.REMOVED_LOCALLY}"
            in result.flat_stderr
        )
        assert seed.token(legacy) is None
        assert seed.active() is None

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
        assert broker.requests == []
        assert seed.token(cred) is None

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
