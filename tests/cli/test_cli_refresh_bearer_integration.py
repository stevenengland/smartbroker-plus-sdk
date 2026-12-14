"""Network-boundary integration tests for the CLI's bearer refresh.

These tests drive real CLI commands through the genuine refresh path; only
the network is fake. They prove an expired bearer is refreshed before an
order request (PRD old#337 User Story 1) and that ``auth refresh`` resolves each
credential's own authorization server.
"""

import dataclasses
import errno
import logging
import os
import sys
import time

import httpx
import pytest
from mockito import when

from smartbroker_plus_sdk import CachedToken, FileTokenCache
from tests._fake_broker import (
    Answer,
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
)
from tests._recorded_requests import (
    form_of,
)
from tests._seeding import (
    SeededCredential,
    Seeder,
)
from tests._token_state import (
    EXPIRED,
    FRESH,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._help_tree import (
    panel_rows,
)
import tests.cli._refresh_support as refresh_support
from tests.cli._selector_conflict import (
    PROD_AUTH_BASE,
    SAND_AUTH_BASE,
    cache_files,
    selector_conflict,
)

_SUPPLIED_SECRET = "supplied-secret"  # pragma: allowlist secret
_SECRET_ENV = {"SMARTBROKER_CLIENT_SECRET": _SUPPLIED_SECRET}
_KEPT_NOTE = f"Another command updated {refresh_support.ACTIVE_LABEL} meanwhile; its tokens were kept."
_LOGGED_OUT = f"{refresh_support.ACTIVE_LABEL} was logged out meanwhile"
_LOGIN_AGAIN = "Run 'sbplus auth login --env sand'"
_CUSTOM_AUTH_BASE = "https://auth.example.com/realms/x"
_CUSTOM_TOKEN_PATH = "/realms/x/protocol/openid-connect/token"


def _option_help(rows: list[str], option: str) -> str:
    """The help text of ``option``, its continuation rows joined."""
    found: list[str] = []
    inside = False
    for row in rows:
        words = row.split()
        if words and words[0].startswith("-"):
            inside = words[0] == option
            words = words[1:]
        if inside:
            found.extend(words)
    return " ".join(found)


class TestBearerRefreshReachesCommand:
    def test_expired_bearer_order_command_refreshes_and_succeeds(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        refresh_support.seed_active(seed)
        cancel = broker.on("DELETE", refresh_support.CANCEL_PATH, status=204)

        result = sbplus("orders", "cancel", "ord-1", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert cancel.hits == 1
        assert cancel.requests[0].headers["Authorization"] == (
            f"Bearer {broker.oauth.latest.access_token}"
        )

    def test_refreshed_bearer_is_persisted_to_cache(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = refresh_support.seed_active(seed)
        broker.on("DELETE", refresh_support.CANCEL_PATH, status=204)

        result = sbplus("orders", "cancel", "ord-1", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        stored = seed.token(credential)
        assert stored is not None
        assert stored.access_token == broker.oauth.latest.access_token
        assert stored.client_secret == refresh_support.CACHED_SECRET


class TestAuthRefreshRealClientFactory:
    def test_named_alias_refresh_resolves_endpoints_from_prefs(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = refresh_support.seed_named(seed)

        result = sbplus("auth", "refresh", "named")

        assert result.exit_code == 0, result.output
        assert "Refreshed" in result.output
        assert [req.url.host for req in broker.oauth.token_requests] == [
            refresh_support.SAND_AUTH_HOST
        ]
        stored = seed.token(credential)
        assert stored is not None
        assert stored.access_token == broker.oauth.latest.access_token

    @pytest.mark.parametrize(
        ("argv", "label"),
        [(("named",), refresh_support.NAMED_LABEL), ((), refresh_support.ACTIVE_LABEL)],
        ids=["alias", "active"],
    )
    @pytest.mark.parametrize(
        ("options", "env"),
        [
            ((), {"SMARTBROKER_ENV": "prod"}),
            (("--auth-base-url", PROD_AUTH_BASE), {}),
            (("--env", "sand", "--auth-base-url", PROD_AUTH_BASE), {}),
        ],
        ids=["environment", "auth-base-url", "auth-base-url-wins-over-env"],
    )
    def test_a_selector_naming_another_server_is_refused_before_any_request(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        argv: tuple[str, ...],
        label: str,
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        refresh_support.seed_active(seed)
        refresh_support.seed_named(seed)
        before = cache_files(seed)

        result = sbplus(*options, "auth", "refresh", *argv, env=env)

        assert result.exit_code == 2, result.output
        assert (
            selector_conflict(label, SAND_AUTH_BASE, PROD_AUTH_BASE)
            in result.flat_stderr
        )
        assert broker.requests == []
        assert cache_files(seed) == before

    @pytest.mark.parametrize("argv", [("named",), ()], ids=["alias", "active"])
    @pytest.mark.parametrize(
        ("options", "env"),
        [
            ((), {"SMARTBROKER_ENV": "sand"}),
            (("--auth-base-url", SAND_AUTH_BASE), {}),
            (("--env", "prod", "--auth-base-url", SAND_AUTH_BASE), {}),
        ],
        ids=["environment", "auth-base-url", "auth-base-url-wins-over-env"],
    )
    def test_a_selector_naming_the_own_server_refreshes_there(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        argv: tuple[str, ...],
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        refresh_support.seed_active(seed)
        refresh_support.seed_named(seed)

        result = sbplus(*options, "auth", "refresh", *argv, env=env)

        assert result.exit_code == 0, result.output
        assert [req.url.host for req in broker.oauth.token_requests] == [
            refresh_support.SAND_AUTH_HOST
        ]

    @pytest.mark.parametrize(
        "rotate", [(), (refresh_support.ROTATE,)], ids=["bound", "rotate"]
    )
    def test_the_selector_is_refused_before_the_supplied_secret(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        rotate: tuple[str, ...],
    ) -> None:
        refresh_support.seed_active(seed)
        before = cache_files(seed)

        result = sbplus(
            "--env",
            "prod",
            "auth",
            "refresh",
            *rotate,
            env={"SMARTBROKER_CLIENT_SECRET": refresh_support.ROTATED_SECRET},
        )

        assert result.exit_code == 2, result.output
        assert (
            selector_conflict(
                refresh_support.ACTIVE_LABEL, SAND_AUTH_BASE, PROD_AUTH_BASE
            )
            in result.flat_stderr
        )
        assert "is not the one bound to" not in result.flat_stderr
        assert broker.requests == []
        assert cache_files(seed) == before

    def test_a_row_without_a_stored_issuer_is_not_refreshed_via_globals(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.without_prefs(
            refresh_support.BASE_URL, client_id="active-client", token=EXPIRED
        )

        result = sbplus("auth", "refresh", env={"SMARTBROKER_ENV": "prod"})

        assert result.exit_code == 2
        assert broker.requests == []
        assert "No authorization server is stored" in result.flat

    def test_a_secret_for_a_row_without_preferences_points_at_unsetting_it(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # Given the active pair has no preferences row and no cached secret
        seed.without_prefs(
            refresh_support.BASE_URL,
            client_id="active-client",
            token=EXPIRED,
            client_secret=None,
        )

        # When it is refreshed with a secret supplied
        result = sbplus(
            "--client-secret", refresh_support.ROTATED_SECRET, "auth", "refresh"
        )

        # Then the hint is one that can work: no alias resolves for a rotation
        assert result.exit_code == 2, result.output
        assert broker.requests == []
        assert (
            "Drop --client-secret or unset SMARTBROKER_CLIENT_SECRET"
            in result.flat_stderr
        )
        assert refresh_support.ROTATE not in result.flat_stderr
        assert refresh_support.ROTATED_SECRET not in result.output


class TestAuthRefreshTokenEndpointServerFault:
    def test_refresh_exits_with_the_server_error_code(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        refresh_support.seed_named(seed)
        down = broker.on(
            "POST",
            refresh_support.SAND_TOKEN_PATH,
            status=503,
            content=b"<html><body>Down for maintenance</body></html>",
            headers={"content-type": "text/html"},
        )

        result = sbplus("auth", "refresh", "named")

        assert result.exit_code == 5
        assert down.hits == 1


class TestAuthRefreshRotatesTheClientSecret:
    """Only ``--rotate-client-secret`` binds a supplied secret to a credential."""

    @pytest.mark.parametrize("argv", [(), ("active",)], ids=["active", "alias"])
    @pytest.mark.parametrize(
        ("options", "env"),
        [
            (("--client-secret", refresh_support.ROTATED_SECRET), {}),
            ((), {"SMARTBROKER_CLIENT_SECRET": refresh_support.ROTATED_SECRET}),
        ],
        ids=["flag", "environment"],
    )
    def test_the_supplied_secret_is_sent_to_the_stored_server_and_saved(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        argv: tuple[str, ...],
        options: tuple[str, ...],
        env: dict[str, str],
    ) -> None:
        credential = refresh_support.seed_active(seed, alias="active")

        result = sbplus(
            *options, "auth", "refresh", *argv, refresh_support.ROTATE, env=env
        )

        assert result.exit_code == 0, result.output
        assert [
            (req.url.host, form_of(req)["client_secret"])
            for req in broker.oauth.token_requests
        ] == [(refresh_support.SAND_AUTH_HOST, refresh_support.ROTATED_SECRET)]
        stored = seed.token(credential)
        assert stored is not None
        assert stored.client_secret == refresh_support.ROTATED_SECRET
        assert stored.access_token == broker.oauth.latest.access_token
        assert stored.refresh_token == broker.oauth.latest.refresh_token

    def test_a_named_credential_without_a_secret_is_bound_to_one(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        refresh_support.seed_active(seed)
        named = refresh_support.seed_named(seed, client_secret=None)

        result = sbplus(
            "--client-secret",
            refresh_support.ROTATED_SECRET,
            "auth",
            "refresh",
            "named",
            refresh_support.ROTATE,
        )

        assert result.exit_code == 0, result.output
        stored = seed.token(named)
        assert stored is not None
        assert stored.client_secret == refresh_support.ROTATED_SECRET

    @pytest.mark.parametrize(
        "reject", ["session", "client"], ids=["session-ended", "bad-secret"]
    )
    def test_a_rejected_rotation_keeps_the_previous_tokens_and_secret(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        reject: str,
    ) -> None:
        credential = refresh_support.seed_active(seed)
        if reject == "session":
            broker.oauth.reject_refresh()
        else:
            broker.on(
                "POST",
                refresh_support.SAND_TOKEN_PATH,
                status=401,
                json={
                    "error": "invalid_client",
                    "error_description": "Invalid client or Invalid client credentials",
                },
            )

        result = sbplus(
            "--client-secret",
            refresh_support.ROTATED_SECRET,
            "auth",
            "refresh",
            refresh_support.ROTATE,
        )

        assert result.exit_code != 0
        assert len(broker.requests) == 1
        stored = seed.token(credential)
        assert stored is not None
        assert stored.client_secret == refresh_support.CACHED_SECRET
        assert stored.access_token == credential.access_token
        assert stored.refresh_token == credential.refresh_token
        assert refresh_support.ROTATED_SECRET not in result.output

    def test_an_ended_session_is_recovered_with_the_exported_new_secret(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
    ) -> None:
        credential = seed.credential(
            "sand", token=EXPIRED, client_secret=refresh_support.CACHED_SECRET
        )
        exported = {"SMARTBROKER_CLIENT_SECRET": refresh_support.ROTATED_SECRET}
        broker.oauth.reject_refresh()

        rotation = sbplus(
            "auth", "refresh", "sand", refresh_support.ROTATE, env=exported
        )
        refused = sbplus("auth", "logout", "sand", env=exported)
        logout = sbplus("auth", "logout", "sand")
        login = sbplus(
            "--redirect-uri",
            browser.redirect_uri,
            "auth",
            "login",
            "--env",
            "sand",
            env=exported,
        )

        assert rotation.exit_code != 0
        assert (
            "Run 'sbplus auth logout sand' with neither --client-secret nor"
            " SMARTBROKER_CLIENT_SECRET set, then 'sbplus auth login --env sand'"
            " with the new secret"
        ) in rotation.flat_stderr
        assert refused.exit_code == 2
        assert logout.exit_code == 0, logout.output
        assert login.exit_code == 0, login.output
        stored = seed.token(credential)
        assert stored is not None
        assert stored.client_secret == refresh_support.ROTATED_SECRET
        assert (
            refresh_support.ROTATED_SECRET
            not in rotation.output + logout.output + login.output
        )

    def test_rotation_without_a_supplied_secret_is_refused_before_any_request(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        refresh_support.seed_active(seed)

        result = sbplus("auth", "refresh", refresh_support.ROTATE)

        assert result.exit_code == 2
        assert "Configuration Error:" in result.flat_stderr
        assert "--client-secret" in result.flat_stderr
        assert broker.requests == []

    def test_the_flag_is_listed_without_an_environment_variable(
        self, sbplus: Sbplus
    ) -> None:
        rows = panel_rows(sbplus("auth", "refresh", "--help").output, "Options")

        help_text = _option_help(rows, refresh_support.ROTATE)

        assert "bind" in help_text
        assert "env var" not in help_text


_ROTATED_TOKEN = CachedToken(
    access_token="access-rotated",
    refresh_token="refresh-rotated",
    expires_at=time.time() + 3600,
    client_secret=refresh_support.ROTATED_SECRET,
    issuer=SAND_AUTH_BASE,
    environment="sand",
    alias="sand",
)


def _no_content(request: httpx.Request) -> httpx.Response:
    return httpx.Response(204)


class TestARotationDuringAnotherCommandIsKept:
    """A command that began before a rotation never writes the old pair back."""

    def _rotating(
        self, seed: Seeder, credential: SeededCredential, then: Answer
    ) -> Answer:
        """Answer with ``then`` once another process has rotated ``credential``."""

        def answer(request: httpx.Request) -> httpx.Response:
            FileTokenCache(seed.cache_dir).save(credential.key, _ROTATED_TOKEN)
            return then(request)

        return answer

    def test_a_command_that_sent_no_token_request(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = seed.credential(
            "sand",
            base_url=refresh_support.BASE_URL,
            token=FRESH,
            client_secret=refresh_support.CACHED_SECRET,
        )
        broker.on(
            "DELETE",
            refresh_support.CANCEL_PATH,
            answer=self._rotating(seed, credential, _no_content),
        )

        result = sbplus("orders", "cancel", "ord-1", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert seed.token(credential) == _ROTATED_TOKEN

    def test_a_command_that_refreshed_before_the_rotation(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = refresh_support.seed_active(seed)
        broker.on(
            "DELETE",
            refresh_support.CANCEL_PATH,
            answer=self._rotating(seed, credential, _no_content),
        )

        result = sbplus("orders", "cancel", "ord-1", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert broker.oauth.token_requests
        assert seed.token(credential) == _ROTATED_TOKEN

    def test_a_command_that_refreshed_after_the_rotation(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = refresh_support.seed_active(seed)
        broker.on(
            "POST",
            refresh_support.SAND_TOKEN_PATH,
            answer=self._rotating(seed, credential, broker.oauth.answer),
        )
        broker.on("DELETE", refresh_support.CANCEL_PATH, status=204)

        result = sbplus("orders", "cancel", "ord-1", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert seed.token(credential) == _ROTATED_TOKEN

    def test_an_auth_refresh_that_overlaps_a_rotation(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = refresh_support.seed_active(seed)
        broker.on(
            "POST",
            refresh_support.SAND_TOKEN_PATH,
            answer=self._rotating(seed, credential, broker.oauth.answer),
        )

        result = sbplus("auth", "refresh")

        assert result.exit_code == 0, result.output
        assert seed.token(credential) == _ROTATED_TOKEN
        assert _KEPT_NOTE in result.flat_stderr
        assert "Refreshed" not in result.output

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX flock path")
    def test_an_auth_refresh_that_overlaps_a_rotation_where_locks_are_unsupported(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        import fcntl

        def unsupported(fd: int, operation: int) -> None:
            raise OSError(errno.ENOLCK, os.strerror(errno.ENOLCK))

        credential = refresh_support.seed_active(seed)
        when(fcntl).flock(...).thenAnswer(unsupported)
        broker.on(
            "POST",
            refresh_support.SAND_TOKEN_PATH,
            answer=self._rotating(seed, credential, broker.oauth.answer),
        )

        with caplog.at_level(logging.WARNING):
            result = sbplus("auth", "refresh")

        assert result.exit_code == 0, result.output
        assert seed.token(credential) == _ROTATED_TOKEN
        assert _KEPT_NOTE in result.flat_stderr

    def test_an_auth_login_that_refreshes_with_the_cached_secret(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = refresh_support.seed_active(seed)
        broker.on(
            "POST",
            refresh_support.SAND_TOKEN_PATH,
            answer=self._rotating(seed, credential, broker.oauth.answer),
        )

        result = sbplus("auth", "login", "--env", "sand")

        assert result.exit_code == 0, result.output
        assert broker.oauth.token_requests
        assert seed.token(credential) == _ROTATED_TOKEN
        assert _KEPT_NOTE in result.flat_stderr
        assert "Logged in" not in result.output

    def test_an_auth_login_that_falls_back_to_the_browser_with_the_cached_secret(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
    ) -> None:
        credential = refresh_support.seed_active(seed)
        broker.oauth.reject_refresh()
        broker.on(
            "POST",
            refresh_support.SAND_TOKEN_PATH,
            answer=self._rotating(seed, credential, broker.oauth.answer),
        )

        result = sbplus(
            "--redirect-uri", browser.redirect_uri, "auth", "login", "--env", "sand"
        )

        assert result.exit_code == 0, result.output
        assert broker.oauth.forms()[-1]["grant_type"] == "authorization_code"
        assert seed.token(credential) == _ROTATED_TOKEN
        assert _KEPT_NOTE in result.flat_stderr
        assert "Logged in" not in result.output

    def test_an_auth_login_given_the_secret_that_falls_back_to_the_browser(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
    ) -> None:
        credential = refresh_support.seed_active(seed)
        broker.oauth.reject_refresh()
        broker.on(
            "POST",
            refresh_support.SAND_TOKEN_PATH,
            answer=self._rotating(seed, credential, broker.oauth.answer),
        )

        result = sbplus(
            "--redirect-uri",
            browser.redirect_uri,
            "auth",
            "login",
            "--env",
            "sand",
            env=_SECRET_ENV,
        )

        assert result.exit_code == 0, result.output
        assert broker.oauth.forms()[-1]["grant_type"] == "authorization_code"
        stored = seed.token(credential)
        assert stored is not None
        assert stored.client_secret == _SUPPLIED_SECRET
        assert stored.access_token == broker.oauth.latest.access_token
        assert "Logged in" in result.output

    def test_a_rotation_writes_over_a_row_another_command_changed_meanwhile(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = refresh_support.seed_active(seed)
        seeded = seed.token(credential)
        assert seeded is not None
        newer = dataclasses.replace(
            seeded,
            access_token="access-newer",
            refresh_token="refresh-newer",
            expires_at=time.time() + 3600,
        )

        def replaced_meanwhile(request: httpx.Request) -> httpx.Response:
            FileTokenCache(seed.cache_dir).save(credential.key, newer)
            return broker.oauth.answer(request)

        broker.on("POST", refresh_support.SAND_TOKEN_PATH, answer=replaced_meanwhile)

        result = sbplus(
            "auth",
            "refresh",
            refresh_support.ROTATE,
            env={"SMARTBROKER_CLIENT_SECRET": refresh_support.ROTATED_SECRET},
        )

        assert result.exit_code == 0, result.output
        stored = seed.token(credential)
        assert stored is not None
        assert stored.client_secret == refresh_support.ROTATED_SECRET
        assert stored.access_token == broker.oauth.latest.access_token


class TestALogoutDuringAnotherCommandIsKept:
    """A refresh that began before a logout never brings the deleted row back."""

    def _logging_out(
        self, seed: Seeder, credential: SeededCredential, then: Answer
    ) -> Answer:
        """Answer with ``then`` once another process has logged out ``credential``."""

        def answer(request: httpx.Request) -> httpx.Response:
            FileTokenCache(seed.cache_dir).delete(credential.key)
            return then(request)

        return answer

    def test_an_auth_refresh_that_overlaps_a_logout(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = refresh_support.seed_active(seed)
        broker.on(
            "POST",
            refresh_support.SAND_TOKEN_PATH,
            answer=self._logging_out(seed, credential, broker.oauth.answer),
        )

        result = sbplus("auth", "refresh")

        assert result.exit_code == 2
        assert broker.oauth.token_requests
        assert seed.token(credential) is None
        assert f"{_LOGGED_OUT}, so nothing was saved." in result.flat_stderr
        assert f"{_LOGIN_AGAIN} to log in again." in result.flat_stderr
        assert "Refreshed" not in result.output

    def test_a_rotation_that_overlaps_a_logout(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = refresh_support.seed_active(seed)
        broker.on(
            "POST",
            refresh_support.SAND_TOKEN_PATH,
            answer=self._logging_out(seed, credential, broker.oauth.answer),
        )

        result = sbplus(
            "auth",
            "refresh",
            refresh_support.ROTATE,
            env={"SMARTBROKER_CLIENT_SECRET": refresh_support.ROTATED_SECRET},
        )

        assert result.exit_code == 2
        assert broker.oauth.token_requests
        assert seed.token(credential) is None
        assert (
            f"{_LOGGED_OUT}, so the new secret was not saved."
            f" {_LOGIN_AGAIN} with the new secret to log in again."
        ) in result.flat_stderr
        assert refresh_support.ROTATED_SECRET not in result.output

    def test_an_auth_login_that_refreshes_with_the_cached_secret(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = refresh_support.seed_active(seed)
        broker.on(
            "POST",
            refresh_support.SAND_TOKEN_PATH,
            answer=self._logging_out(seed, credential, broker.oauth.answer),
        )

        result = sbplus("auth", "login", "--env", "sand")

        assert result.exit_code == 2
        assert broker.oauth.token_requests
        assert seed.token(credential) is None
        assert f"{_LOGGED_OUT}, so nothing was saved." in result.flat_stderr
        assert "Logged in" not in result.output

    def test_an_auth_login_given_the_secret_that_refreshes(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = refresh_support.seed_active(seed)
        broker.on(
            "POST",
            refresh_support.SAND_TOKEN_PATH,
            answer=self._logging_out(seed, credential, broker.oauth.answer),
        )

        result = sbplus(
            "auth",
            "login",
            "--env",
            "sand",
            env={"SMARTBROKER_CLIENT_SECRET": refresh_support.ROTATED_SECRET},
        )

        assert result.exit_code == 2
        assert broker.oauth.token_requests
        assert seed.token(credential) is None
        assert f"{_LOGGED_OUT}, so nothing was saved." in result.flat_stderr

    def test_an_auth_login_that_falls_back_to_the_browser_with_the_cached_secret(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
    ) -> None:
        credential = refresh_support.seed_active(seed)
        broker.oauth.reject_refresh()
        broker.on(
            "POST",
            refresh_support.SAND_TOKEN_PATH,
            answer=self._logging_out(seed, credential, broker.oauth.answer),
        )

        result = sbplus(
            "--redirect-uri", browser.redirect_uri, "auth", "login", "--env", "sand"
        )

        assert result.exit_code == 2
        assert broker.oauth.forms()[-1]["grant_type"] == "authorization_code"
        assert seed.token(credential) is None
        assert f"{_LOGGED_OUT}, so nothing was saved." in result.flat_stderr

    def test_an_auth_login_given_the_secret_that_falls_back_to_the_browser(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
    ) -> None:
        credential = refresh_support.seed_active(seed)
        broker.oauth.reject_refresh()
        broker.on(
            "POST",
            refresh_support.SAND_TOKEN_PATH,
            answer=self._logging_out(seed, credential, broker.oauth.answer),
        )

        result = sbplus(
            "--redirect-uri",
            browser.redirect_uri,
            "auth",
            "login",
            "--env",
            "sand",
            env=_SECRET_ENV,
        )

        assert result.exit_code == 2
        assert broker.oauth.forms()[-1]["grant_type"] == "authorization_code"
        assert seed.token(credential) is None
        assert f"{_LOGGED_OUT}, so nothing was saved." in result.flat_stderr
        assert "Logged in" not in result.output

    def test_a_custom_server_login_that_overlaps_a_logout(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
    ) -> None:
        credential = seed.custom_server(
            _CUSTOM_AUTH_BASE, base_url=refresh_support.BASE_URL, active=False
        )
        broker.on(
            "POST",
            _CUSTOM_TOKEN_PATH,
            answer=self._logging_out(seed, credential, broker.oauth.answer),
        )

        result = sbplus(
            "--redirect-uri",
            browser.redirect_uri,
            "--base-url",
            refresh_support.BASE_URL,
            "--client-id",
            credential.client_id,
            "--client-secret",
            _SUPPLIED_SECRET,
            "--auth-base-url",
            _CUSTOM_AUTH_BASE,
            "auth",
            "login",
            input="\n",
        )

        assert result.exit_code == 2, result.output
        assert broker.oauth.forms()[-1]["grant_type"] == "authorization_code"
        assert seed.token(credential) is None
        assert "was logged out meanwhile, so nothing was saved." in result.flat_stderr
        assert seed.active() is None

    def test_a_command_whose_refresh_overlaps_a_logout(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = refresh_support.seed_active(seed)
        broker.on(
            "POST",
            refresh_support.SAND_TOKEN_PATH,
            answer=self._logging_out(seed, credential, broker.oauth.answer),
        )
        broker.on("DELETE", refresh_support.CANCEL_PATH, status=204)

        result = sbplus("orders", "cancel", "ord-1", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert broker.oauth.token_requests
        assert seed.token(credential) is None


class TestALoginWithoutACachedRowCreatesIt:
    def test_a_configured_credential_without_tokens_is_saved_on_login(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
    ) -> None:
        key = f"{refresh_support.BASE_URL}|active-client"
        seed.prefs_row(key, "sand", None, "sand")

        result = sbplus(
            "--redirect-uri",
            browser.redirect_uri,
            "auth",
            "login",
            "--env",
            "sand",
            env=_SECRET_ENV,
        )

        assert result.exit_code == 0, result.output
        stored = FileTokenCache(seed.cache_dir).load(key)
        assert stored is not None
        assert stored.client_secret == _SUPPLIED_SECRET
        assert stored.access_token == broker.oauth.latest.access_token
        assert "Logged in" in result.output
