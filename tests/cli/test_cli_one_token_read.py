"""A command reads a credential's token row once, and acts on what it read.

The row that decides whether a command proceeds is also the one whose token
and secret it sends. Another process may replace or remove the row while the
command runs; these tests do that right after the command's first read and
check that the command still sends, or still reports, what that read found.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Callable

import pytest

from smartbroker_plus_sdk import CachedToken, FileTokenCache
from tests._fake_broker import (
    B2B,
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
)
from tests.cli._cache_race import (
    after_first_row_read,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

_BOUND_SECRET = "bound-secret"  # pragma: allowlist secret
_OTHER_SECRET = "other-secret"  # pragma: allowlist secret
_OTHER_ACCESS = "access-from-another-process"
_OTHER_REFRESH = "refresh-from-another-process"
_TYPED_SECRET = "typed-secret"  # pragma: allowlist secret
_SECRET_PROMPT = "Client secret:"  # pragma: allowlist secret
_NO_TOKEN = (
    "Authentication Error: No cached credentials. Run 'sbplus auth login' first."
)
_LOGGED_OUT = "was logged out meanwhile, so nothing was saved."

_Change = Callable[[FileTokenCache, str], None]


def _replace(cache: FileTokenCache, key: str) -> None:
    """Log the credential in again, at the server its row binds if it has one."""
    replacement = CachedToken(
        access_token=_OTHER_ACCESS,
        refresh_token=_OTHER_REFRESH,
        expires_at=0,
        client_secret=_OTHER_SECRET,
    )
    current = cache.load(key)
    if current is not None:
        replacement = dataclasses.replace(
            replacement,
            issuer=current.issuer,
            environment=current.environment,
            alias=current.alias,
        )
    cache.save(key, replacement)


def _remove(cache: FileTokenCache, key: str) -> None:
    cache.delete(key)


@pytest.fixture
def after_first_read(cache_dir: Path) -> Callable[[str, _Change], None]:
    """Change one row right after the first time the CLI reads it."""

    def arm(key: str, change: _Change) -> None:
        after_first_row_read(cache_dir, lambda cache: change(cache, key), key=key)

    return arm


def _sand(seed: Seeder, *, expired: bool = False) -> SeededCredential:
    if expired:
        return seed.credential("sand", token=EXPIRED, client_secret=_BOUND_SECRET)
    return seed.credential("sand", client_secret=_BOUND_SECRET)


def _sent_with_first_read(form: dict[str, str], seeded: SeededCredential) -> None:
    assert form["refresh_token"] == seeded.refresh_token
    assert form["client_secret"] == _BOUND_SECRET


def _assert_committed(result: CliResult, change: _Change) -> None:
    """A replaced row keeps the command's success; a removed one stays removed."""
    if change is _remove:
        assert result.exit_code == 2, result.output
        assert _LOGGED_OUT in result.flat_stderr
    else:
        assert result.exit_code == 0, result.output


def _exchanged_secret(broker: FakeBroker) -> str:
    form = broker.oauth.forms()[-1]
    assert form["grant_type"] == "authorization_code"
    return form["client_secret"]


_CHANGES = pytest.mark.parametrize(
    "change", [_replace, _remove], ids=["replaced", "removed"]
)


class TestDataCommand:
    @_CHANGES
    def test_the_request_carries_the_token_first_read(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        after_first_read: Callable[[str, _Change], None],
        change: _Change,
    ) -> None:
        sand = _sand(seed)
        route = broker.on("GET", f"{B2B}/portfolios", json=[])
        after_first_read(sand.key, change)

        result = sbplus("portfolios", "list")

        assert result.exit_code == 0, result.output
        assert route.requests[0].headers["Authorization"] == (
            f"Bearer {sand.access_token}"
        )

    def test_a_row_written_after_the_first_read_is_not_used(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        after_first_read: Callable[[str, _Change], None],
    ) -> None:
        sand = _sand(seed)
        FileTokenCache(seed.cache_dir).delete(sand.key)
        after_first_read(sand.key, _replace)

        result = sbplus("portfolios", "list")

        assert result.exit_code == 2, result.output
        assert _NO_TOKEN in result.flat_stderr
        assert broker.requests == []


class TestAuthRefresh:
    @_CHANGES
    def test_the_refresh_sends_the_pair_first_read(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        after_first_read: Callable[[str, _Change], None],
        change: _Change,
    ) -> None:
        sand = _sand(seed, expired=True)
        after_first_read(sand.key, change)

        result = sbplus("auth", "refresh")

        _assert_committed(result, change)
        _sent_with_first_read(broker.oauth.forms()[0], sand)


class TestLogin:
    @_CHANGES
    def test_the_refresh_sends_the_pair_first_read(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        after_first_read: Callable[[str, _Change], None],
        change: _Change,
    ) -> None:
        sand = _sand(seed, expired=True)
        after_first_read(sand.key, change)

        result = sbplus("auth", "login", "--env", "sand")

        _assert_committed(result, change)
        _sent_with_first_read(broker.oauth.forms()[0], sand)

    @_CHANGES
    def test_a_valid_token_first_read_activates_without_a_request(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        after_first_read: Callable[[str, _Change], None],
        change: _Change,
    ) -> None:
        sand = seed.credential("sand", client_secret=_BOUND_SECRET, active=False)
        after_first_read(sand.key, change)

        result = sbplus("auth", "login", "--env", "sand")

        assert result.exit_code == 0, result.output
        assert broker.requests == []

    def test_the_fallback_prompts_when_the_first_read_found_no_row(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        after_first_read: Callable[[str, _Change], None],
    ) -> None:
        sand = _sand(seed)
        FileTokenCache(seed.cache_dir).delete(sand.key)
        after_first_read(sand.key, _replace)

        result = sbplus(
            "--redirect-uri",
            browser.redirect_uri,
            "auth",
            "login",
            "--env",
            "sand",
            input=f"{_TYPED_SECRET}\n",
            tty=True,
        )

        assert result.exit_code == 0, result.output
        assert _SECRET_PROMPT in result.output
        assert _exchanged_secret(broker) == _TYPED_SECRET

    @_CHANGES
    @pytest.mark.parametrize("picked", [False, True], ids=["targeted", "picked"])
    def test_the_fallback_exchanges_the_secret_first_read(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        after_first_read: Callable[[str, _Change], None],
        change: _Change,
        picked: bool,
    ) -> None:
        sand = _sand(seed, expired=True)
        broker.oauth.reject_refresh()
        after_first_read(sand.key, change)
        chooser = [] if picked else ["--env", "sand"]

        result = sbplus(
            "--redirect-uri",
            browser.redirect_uri,
            "auth",
            "login",
            *chooser,
            input="1\n" if picked else None,
        )

        _assert_committed(result, change)
        assert _SECRET_PROMPT not in result.output
        _sent_with_first_read(broker.oauth.forms()[0], sand)
        assert _exchanged_secret(broker) == _BOUND_SECRET

    @pytest.mark.parametrize("picked", [False, True], ids=["targeted", "picked"])
    def test_a_secret_typed_for_a_row_without_one_is_saved_over_a_changed_row(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        after_first_read: Callable[[str, _Change], None],
        picked: bool,
    ) -> None:
        sand = seed.credential("sand", token=EXPIRED, client_secret=None)
        broker.oauth.reject_refresh()
        after_first_read(sand.key, _replace)
        chooser = [] if picked else ["--env", "sand"]
        pick = "1\n" if picked else ""

        result = sbplus(
            "--redirect-uri",
            browser.redirect_uri,
            "auth",
            "login",
            *chooser,
            input=f"{pick}{_TYPED_SECRET}\n",
            tty=True,
        )

        assert result.exit_code == 0, result.output
        assert _SECRET_PROMPT in result.output
        assert _exchanged_secret(broker) == _TYPED_SECRET
        saved = FileTokenCache(seed.cache_dir).load(sand.key)
        assert saved is not None
        assert saved.client_secret == _TYPED_SECRET


class TestLogout:
    @_CHANGES
    def test_the_revocation_sends_the_pair_first_read(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        after_first_read: Callable[[str, _Change], None],
        change: _Change,
    ) -> None:
        sand = _sand(seed)
        after_first_read(sand.key, change)

        result = sbplus("auth", "logout")

        assert result.exit_code == 0, result.output
        _sent_with_first_read(form_of(broker.oauth.logout_requests[0]), sand)

    @_CHANGES
    def test_logout_all_revokes_with_the_pair_first_read(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        after_first_read: Callable[[str, _Change], None],
        change: _Change,
    ) -> None:
        sand = _sand(seed)
        after_first_read(sand.key, change)

        result = sbplus("auth", "logout", "--all")

        assert result.exit_code == 0, result.output
        _sent_with_first_read(form_of(broker.oauth.logout_requests[0]), sand)


class TestStatus:
    @_CHANGES
    @pytest.mark.parametrize("named", [False, True], ids=["active", "named"])
    def test_the_block_view_reports_the_row_first_read(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        after_first_read: Callable[[str, _Change], None],
        change: _Change,
        named: bool,
    ) -> None:
        sand = _sand(seed)
        after_first_read(sand.key, change)
        alias = ["sand"] if named else []

        result = sbplus("auth", "status", *alias)

        assert result.exit_code == 0, result.output
        assert "Status: VALID" in result.stdout
        assert "NOT_LOGGED_IN" not in result.stdout

    def test_a_row_written_after_the_first_read_is_not_reported(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        after_first_read: Callable[[str, _Change], None],
    ) -> None:
        sand = _sand(seed)
        FileTokenCache(seed.cache_dir).delete(sand.key)
        after_first_read(sand.key, _replace)

        result = sbplus("auth", "status")

        assert result.exit_code == 0, result.output
        assert "NOT_LOGGED_IN" in result.stdout
        assert "Status:" not in result.stdout

    @_CHANGES
    def test_the_table_reports_the_row_first_read(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        after_first_read: Callable[[str, _Change], None],
        change: _Change,
    ) -> None:
        sand = _sand(seed)
        after_first_read(sand.key, change)

        result = sbplus("auth", "status", "--all")

        assert result.exit_code == 0, result.output
        assert "VALID" in result.stdout
        assert "EXPIRED" not in result.stdout
        assert "CORRUPT" not in result.stdout
