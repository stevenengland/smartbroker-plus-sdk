"""The CLI's session surface: persisted expiry, status line, notice, exit 11."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Callable, ContextManager, Optional

import pytest

from smartbroker_plus_sdk import FileTokenCache
from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
)
from tests._seeding import (
    CLIENT_ID,
    CLIENT_SECRET,
    SeededCredential,
    Seeder,
)
from tests._token_state import (
    EXPIRED,
    FRESH,
    TokenState,
    session_ending_in,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._interactive_run import (
    run_interactive,
)

_DAY = 24 * 60 * 60
_PORTFOLIOS_PATH = f"{B2B}/portfolios"
_LIST = ("-o", "json", "portfolios", "list")
_NOTICE_FRAGMENT = "Your session ends on"
_LIBRARY_RECOVERY = "log out, then log in to start a new session"
# Clock drift between seeding the cache and reading it back.
_TOLERANCE = 5

SessionEndWarning = Callable[[], ContextManager[None]]


def _stored_end(seed: Seeder, credential: SeededCredential) -> Optional[float]:
    stored = seed.token(credential)
    assert stored is not None
    return stored.refresh_expires_at


def _end_date(seed: Seeder, credential: SeededCredential) -> str:
    end = _stored_end(seed, credential)
    assert end is not None
    return datetime.fromtimestamp(end, tz=timezone.utc).date().isoformat()


def _listed(seed: Seeder, broker: FakeBroker, token: TokenState) -> SeededCredential:
    credential = seed.credential(token=token)
    broker.on("GET", _PORTFOLIOS_PATH, json=[])
    return credential


def _ended(seed: Seeder, broker: FakeBroker) -> SeededCredential:
    credential = seed.credential(token=session_ending_in(-1 / 24, expires_in=-3600))
    broker.oauth.reject_refresh("Session not active")
    return credential


class TestPersistAndReseed:
    """The session end survives the trip through the token cache."""

    def test_the_stored_end_does_not_move_without_a_token_response(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = _listed(seed, broker, session_ending_in(20))
        end = _stored_end(seed, credential)

        for _ in range(3):
            assert sbplus(*_LIST).exit_code == 0

        assert _stored_end(seed, credential) == end

    def test_an_unrecorded_end_stays_unrecorded(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = _listed(seed, broker, FRESH)

        assert sbplus(*_LIST).exit_code == 0

        assert _stored_end(seed, credential) is None

    def test_a_past_end_survives_a_command_that_exits_eleven(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        session_end_warning: SessionEndWarning,
    ) -> None:
        credential = _ended(seed, broker)
        end = _stored_end(seed, credential)

        with session_end_warning():
            result = sbplus(*_LIST)

        assert result.exit_code == 11
        assert _stored_end(seed, credential) == end
        assert "(UTC), ended" in sbplus("auth", "status").output

    def test_an_implicit_refresh_persists_the_new_end(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = _listed(seed, broker, EXPIRED)
        broker.oauth.refresh_expires_in = 25 * _DAY

        assert sbplus(*_LIST).exit_code == 0

        assert _stored_end(seed, credential) == pytest.approx(
            time.time() + 25 * _DAY, abs=_TOLERANCE
        )

    def test_login_persists_the_end(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser, seed: Seeder
    ) -> None:
        broker.oauth.refresh_expires_in = 30 * _DAY

        result = sbplus(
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
            input="y\n\n",
        )

        assert result.exit_code == 0, result.output
        cache = FileTokenCache(seed.cache_dir)
        ends = [cache.load(key) for key in seed.cached_keys()]
        assert len(ends) == 1, ends
        assert ends[0] is not None
        assert ends[0].refresh_expires_at == pytest.approx(
            time.time() + 30 * _DAY, abs=_TOLERANCE
        )

    def test_logging_in_on_a_cached_pair_refreshes_and_persists_the_end(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = seed.credential(token=EXPIRED)
        broker.oauth.refresh_expires_in = 9 * _DAY

        result = sbplus(
            "--client-id",
            CLIENT_ID,
            "--client-secret",
            CLIENT_SECRET,
            "auth",
            "login",
            "--env",
            "sand",
        )

        assert result.exit_code == 0, result.output
        assert [form["grant_type"] for form in broker.oauth.forms()] == [
            "refresh_token"
        ]
        assert _stored_end(seed, credential) == pytest.approx(
            time.time() + 9 * _DAY, abs=_TOLERANCE
        )

    def test_auth_refresh_persists_the_end(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        session_end_warning: SessionEndWarning,
    ) -> None:
        credential = seed.credential(token=EXPIRED)
        broker.oauth.refresh_expires_in = 5 * _DAY

        with session_end_warning():
            result = sbplus("auth", "refresh")

        assert result.exit_code == 0, result.output
        assert _stored_end(seed, credential) == pytest.approx(
            time.time() + 5 * _DAY, abs=_TOLERANCE
        )

    def test_automatic_relogin_records_the_new_end(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        session_end_warning: SessionEndWarning,
    ) -> None:
        credential = _ended(seed, broker)
        broker.on("GET", _PORTFOLIOS_PATH, json=[])
        broker.oauth.refresh_expires_in = 30 * _DAY

        with session_end_warning():
            result = run_interactive(
                sbplus, "--redirect-uri", browser.redirect_uri, *_LIST
            )

        assert result.exit_code == 0, result.output
        stored = seed.token(credential)
        assert stored is not None
        assert stored.access_token == broker.oauth.latest.access_token
        assert stored.refresh_expires_at == pytest.approx(
            time.time() + 30 * _DAY, abs=_TOLERANCE
        )


class TestNearExpiryNoticeAfterRelogin:
    """The command retried after a re-login prints the notice for the new end.

    A login alone keeps the old end, so the re-login can report one inside
    the window.
    """

    def test_an_end_first_reported_by_the_relogin_is_announced(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        session_end_warning: SessionEndWarning,
    ) -> None:
        credential = seed.credential(token=EXPIRED)
        broker.oauth.reject_refresh("Token is not active")
        broker.on("GET", _PORTFOLIOS_PATH, json=[])
        broker.oauth.refresh_expires_in = 3 * _DAY + 3600

        with session_end_warning():
            result = run_interactive(
                sbplus, "--redirect-uri", browser.redirect_uri, *_LIST
            )

        end_date = _end_date(seed, credential)
        assert result.exit_code == 0, result.output
        assert result.stdout == "[]\n"
        assert result.stderr.count(_NOTICE_FRAGMENT) == 1
        assert f"{_NOTICE_FRAGMENT} {end_date} (UTC), 3 days left." in result.stderr

    def test_an_end_the_first_attempt_announced_is_not_repeated(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        session_end_warning: SessionEndWarning,
    ) -> None:
        seed.credential(token=session_ending_in(3 + 1 / 24, expires_in=-3600))
        broker.oauth.reject_refresh("Token is not active")
        broker.on("GET", _PORTFOLIOS_PATH, json=[])
        broker.oauth.refresh_expires_in = 3 * _DAY + 3600

        with session_end_warning():
            result = run_interactive(
                sbplus, "--redirect-uri", browser.redirect_uri, *_LIST
            )

        assert result.exit_code == 0, result.output
        assert result.stderr.count(_NOTICE_FRAGMENT) == 1


class TestAuthStatusShowsTheSessionEnd:
    def _status(self, sbplus: Sbplus, *extra: str) -> str:
        result = sbplus("-o", "table", "auth", "status", *extra)
        assert result.exit_code == 0, result.output
        return result.output

    def test_shows_the_end_date_and_the_days_left(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        credential = seed.credential(token=session_ending_in(12 + 1 / 24))

        output = self._status(sbplus)

        end_date = _end_date(seed, credential)
        assert f"Session ends: {end_date} (UTC), 12 days left" in output

    def test_shows_unknown_when_the_end_was_never_recorded(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential(token=FRESH)

        assert "Session ends: unknown" in self._status(sbplus)

    def test_a_past_end_reads_as_ended(self, sbplus: Sbplus, seed: Seeder) -> None:
        seed.credential(token=session_ending_in(-1))

        assert "(UTC), ended" in self._status(sbplus)

    def test_the_table_view_has_a_session_column(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential(token=session_ending_in(3 + 1 / 24))

        output = self._status(sbplus, "--all")

        # The table wraps its cells, so only the pieces are stable.
        assert "Session" in output
        assert "days left" in output


class TestNearExpiryNotice:
    @pytest.mark.parametrize("options", [(), ("--non-interactive",)])
    def test_one_stderr_line_within_seven_days(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        session_end_warning: SessionEndWarning,
        options: tuple[str, ...],
    ) -> None:
        credential = _listed(seed, broker, session_ending_in(3 + 1 / 24))

        with session_end_warning():
            result = sbplus(*options, *_LIST)

        end_date = _end_date(seed, credential)
        assert result.exit_code == 0, result.output
        assert result.stdout == "[]\n"
        assert result.stderr.count(_NOTICE_FRAGMENT) == 1
        assert f"{_NOTICE_FRAGMENT} {end_date} (UTC), 3 days left." in result.stderr
        assert "sbplus auth logout" in result.flat_stderr
        assert "sbplus auth login" in result.flat_stderr

    def test_no_notice_beyond_seven_days(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _listed(seed, broker, session_ending_in(8))

        result = sbplus(*_LIST)

        assert result.exit_code == 0
        assert result.stderr == ""

    def test_no_notice_when_the_end_is_unknown(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _listed(seed, broker, FRESH)

        result = sbplus(*_LIST)

        assert result.stderr == ""

    def test_the_notice_never_names_a_token(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        session_end_warning: SessionEndWarning,
    ) -> None:
        credential = _listed(seed, broker, session_ending_in(1))

        with session_end_warning():
            result = sbplus(*_LIST)

        assert _NOTICE_FRAGMENT in result.stderr
        assert credential.access_token not in result.stderr
        assert credential.refresh_token not in result.stderr
        assert credential.client_id not in result.stderr


class TestSessionEndedExitsEleven:
    @pytest.mark.parametrize(
        ("tty", "options"),
        [(False, ()), (False, ("--non-interactive",)), (True, ("--non-interactive",))],
        ids=["no-terminal", "non-interactive", "terminal-but-non-interactive"],
    )
    def test_exits_eleven_without_opening_a_browser(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        tty: bool,
        options: tuple[str, ...],
    ) -> None:
        # Without the browser fixture any attempt to open one fails the test.
        seed.credential(token=EXPIRED)
        broker.oauth.reject_refresh("Session not active")

        result = sbplus(*options, *_LIST, tty=tty)

        assert result.exit_code == 11
        assert "Session Expired" in result.stderr

    def test_the_message_names_both_commands_and_the_servers_words_once(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential(token=EXPIRED)
        broker.oauth.reject_refresh("Session not active")

        result = sbplus(*_LIST)

        stderr = result.flat_stderr
        assert "sbplus auth logout" in stderr
        assert "sbplus auth login" in stderr
        assert stderr.count("(invalid_grant: Session not active)") == 1
        assert _LIBRARY_RECOVERY not in stderr
