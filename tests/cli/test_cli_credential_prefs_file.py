"""The CLI's ``credential_prefs.json``: what it accepts, writes and repairs.

The preferences store is internal, so its rules are pinned where an
operator meets them: a hand-edited or corrupt file read by ``auth list``,
the file and directory modes after ``auth login`` writes a row, the
one-credential-per-environment guard on login, and the rename of a legacy
``account_prefs.json`` on first use. The on-disk shape a login writes is
held to the seeder's by ``test_cli_seeded_prefs_contract.py``.
"""

from __future__ import annotations

import json
import logging
import os
import stat
import sys
from pathlib import Path
from typing import Any

import pytest

from smartbroker_plus_sdk import ActiveCredential
from tests._fake_browser import (
    FakeBrowser,
)
from tests._seeding import (
    CLIENT_ID,
    CLIENT_SECRET,
    PREFS_FILENAME,
    Seeder,
    api_base_of,
    cache_key,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

# The documented parent logger: module paths below it are internal.
_SDK_LOGGER = "smartbroker_plus_sdk"
_SAND_URL = "https://api.sand.paas.winning.wocio.de"
_CUSTOM_API = "https://api.example.test"
_CUSTOM_AUTH = "https://sso.example.test/realms/x"
_OTHER_AUTH = "https://sso-b.example.test/realms/y"
_POSIX_ONLY = pytest.mark.skipif(
    sys.platform == "win32", reason="POSIX file modes not enforced on Windows"
)


def _write_prefs(seed: Seeder, rows: dict[str, Any]) -> Path:
    seed.cache_dir.mkdir(parents=True, exist_ok=True)
    path = seed.cache_dir / PREFS_FILENAME
    path.write_text(json.dumps(rows), encoding="utf-8")
    return path


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def _login(sbplus: Sbplus, browser: FakeBrowser, *argv: str, answers: str) -> CliResult:
    return sbplus(
        "--redirect-uri",
        browser.redirect_uri,
        "--client-id",
        CLIENT_ID,
        "--client-secret",
        CLIENT_SECRET,
        *argv,
        input=answers,
    )


def _custom_login(
    sbplus: Sbplus, browser: FakeBrowser, base_url: str, answers: str
) -> CliResult:
    return _login(
        sbplus,
        browser,
        "--auth-base-url",
        _CUSTOM_AUTH,
        "--base-url",
        base_url,
        "auth",
        "login",
        answers=answers,
    )


class TestHandEditedRows:
    """A row the store cannot read is dropped with a warning, never fatal."""

    @pytest.mark.parametrize(
        "row",
        [
            pytest.param({"environment": "sand"}, id="schema-version-missing"),
            pytest.param(
                {
                    "schema_version": 2,
                    "environment": "sand",
                    "auth_base_override": None,
                },
                id="schema-version-wrong",
            ),
            pytest.param(
                {"schema_version": 1, "environment": None, "auth_base_override": None},
                id="neither-server",
            ),
            pytest.param(
                {
                    "schema_version": 1,
                    "environment": "sand",
                    "auth_base_override": _CUSTOM_AUTH,
                    "alias": "both",
                },
                id="both-servers",
            ),
        ],
    )
    def test_a_malformed_row_is_listed_as_its_raw_key(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        caplog: pytest.LogCaptureFixture,
        row: dict[str, Any],
    ) -> None:
        cred = seed.without_prefs(api_base_of("sand"))
        _write_prefs(seed, {cred.key: row})

        with caplog.at_level(logging.WARNING, logger=_SDK_LOGGER):
            result = sbplus("auth", "list")

        assert result.exit_code == 0, result.output
        assert result.stdout.splitlines() == [f"* {cred.key}"]
        assert "Malformed credential_prefs entry" in caplog.text

    def test_either_server_alone_is_a_valid_row(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        sand = seed.without_prefs(api_base_of("sand"))
        custom = seed.without_prefs(_CUSTOM_API, active=False)
        _write_prefs(
            seed,
            {
                sand.key: {
                    "schema_version": 1,
                    "environment": "sand",
                    "auth_base_override": None,
                    "alias": "my-sand",
                },
                custom.key: {
                    "schema_version": 1,
                    "environment": None,
                    "auth_base_override": _CUSTOM_AUTH,
                    "alias": "my-label",
                },
            },
        )

        result = sbplus("auth", "list")

        assert result.exit_code == 0, result.output
        assert result.stdout.splitlines() == ["* my-sand", "  my-label"]


class TestUnreadableFile:
    def test_a_corrupt_file_reads_as_empty(
        self, sbplus: Sbplus, seed: Seeder, caplog: pytest.LogCaptureFixture
    ) -> None:
        cred = seed.without_prefs(api_base_of("sand"))
        (seed.cache_dir / PREFS_FILENAME).write_text(
            "{{not valid json", encoding="utf-8"
        )

        with caplog.at_level(logging.WARNING, logger=_SDK_LOGGER):
            result = sbplus("auth", "list")

        assert result.exit_code == 0, result.output
        assert result.stdout.splitlines() == [f"* {cred.key}"]
        assert "Corrupt credential_prefs" in caplog.text

    def test_a_credential_missing_from_the_file_has_no_alias(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        seed.credential("sand")
        unlisted = seed.without_prefs(_CUSTOM_API, active=False)

        result = sbplus("auth", "list")

        assert result.exit_code == 0, result.output
        assert result.stdout.splitlines() == ["* sand", f"  {unlisted.key}"]


class TestWrittenByLogin:
    @_POSIX_ONLY
    def test_a_login_writes_the_file_0600_in_a_0700_directory(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser
    ) -> None:
        result = _custom_login(sbplus, browser, _CUSTOM_API, "y\nmine\n")

        assert result.exit_code == 0, result.output
        assert _mode(seed.cache_dir) == 0o700
        assert _mode(seed.cache_dir / PREFS_FILENAME) == 0o600

    def test_the_written_row_is_read_back_by_the_next_command(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser
    ) -> None:
        login = _custom_login(sbplus, browser, _CUSTOM_API, "y\nmine\n")

        status = sbplus("auth", "status", "mine")

        assert login.exit_code == 0, login.output
        assert seed.stored_prefs()[cache_key(_CUSTOM_API, CLIENT_ID)] == {
            "schema_version": 1,
            "environment": None,
            "auth_base_override": _CUSTOM_AUTH,
            "alias": "mine",
        }
        assert status.exit_code == 0, status.output
        assert f"mine ({CLIENT_ID} @ {_CUSTOM_API})" in status.stdout

    def test_a_relogin_replaces_its_own_row_and_keeps_the_others(
        self, sbplus: Sbplus, seed: Seeder, browser: FakeBrowser
    ) -> None:
        own = seed.custom_server(_CUSTOM_AUTH, base_url=_CUSTOM_API, alias="first")
        other = seed.custom_server(
            _OTHER_AUTH,
            base_url="https://api-b.example.test",
            alias="other",
            active=False,
        )
        other_row = seed.stored_prefs()[other.key]

        result = _custom_login(sbplus, browser, _CUSTOM_API, "second\n")

        assert result.exit_code == 0, result.output
        stored = seed.stored_prefs()
        assert set(stored) == {own.key, other.key}
        assert stored[own.key]["alias"] == "second"
        assert stored[other.key] == other_row

    @_POSIX_ONLY
    def test_a_migration_write_restores_the_file_mode(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        cred = seed.without_prefs(api_base_of("sand"))
        seed.prefs_row(cred.key, "sand", None, None)
        os.chmod(seed.cache_dir / PREFS_FILENAME, 0o644)

        result = sbplus("auth", "list")

        assert result.exit_code == 0, result.output
        assert _mode(seed.cache_dir / PREFS_FILENAME) == 0o600


class TestOneCredentialPerEnvironment:
    """The store refuses a second row for a named environment, even one it cannot read."""

    @pytest.mark.parametrize("env", ["sand", "prod"])
    def test_a_hidden_row_for_the_environment_refuses_a_new_one(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        browser: FakeBrowser,
        caplog: pytest.LogCaptureFixture,
        env: str,
    ) -> None:
        hidden_key = "https://api.elsewhere.test|other-client"
        _write_prefs(
            seed,
            {
                hidden_key: {
                    "schema_version": 1,
                    "environment": env,
                    "auth_base_override": _CUSTOM_AUTH,
                }
            },
        )

        with caplog.at_level(logging.WARNING, logger=_SDK_LOGGER):
            result = _login(
                sbplus, browser, "auth", "login", "--env", env, answers="y\n\n"
            )

        assert result.exit_code == 1
        assert (
            f"A {env!r} credential already exists (key {hidden_key!r}). "
            "Only one credential per environment is allowed."
        ) in result.flat_stderr
        assert seed.active() is None
        assert list(seed.stored_prefs()) == [hidden_key]
        assert browser.opened == []
        assert seed.cached_keys() == []

    def test_a_refused_login_leaves_the_token_cache_and_active_pointer_alone(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        browser: FakeBrowser,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        # Given an active custom credential and a malformed sand row
        current = seed.custom_server(_CUSTOM_AUTH, base_url=_CUSTOM_API, alias="mine")
        hidden_key = "https://api.elsewhere.test|other-client"
        rows = seed.stored_prefs()
        rows[hidden_key] = {"schema_version": 2, "environment": "sand"}
        _write_prefs(seed, rows)
        prefs_before = seed.stored_prefs()

        # When a new sand client logs in
        with caplog.at_level(logging.WARNING, logger=_SDK_LOGGER):
            result = _login(
                sbplus, browser, "auth", "login", "--env", "sand", answers="y\n\n"
            )

        # Then it is refused before the browser opens, and nothing changed
        assert result.exit_code == 1
        assert "Only one credential per environment is allowed." in (result.flat_stderr)
        assert browser.opened == []
        assert seed.cached_keys() == [current.key]
        assert seed.active() == ActiveCredential(
            base_url=_CUSTOM_API, client_id=CLIENT_ID
        )
        assert seed.stored_prefs() == prefs_before

    def test_a_row_written_during_the_browser_round_trip_is_refused_by_save(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        browser: FakeBrowser,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        # Given a sand login that the store admits when the browser opens,
        # and another process that writes a malformed sand row before the
        # callback arrives
        hidden_key = "https://api.elsewhere.test|other-client"

        def other_process_writes_a_sand_row() -> None:
            _write_prefs(
                seed, {hidden_key: {"schema_version": 2, "environment": "sand"}}
            )

        browser.before_callback(other_process_writes_a_sand_row)

        # When the login goes on to save its row
        with caplog.at_level(logging.WARNING, logger=_SDK_LOGGER):
            result = _login(
                sbplus, browser, "auth", "login", "--env", "sand", answers="y\n\n"
            )

        # Then save refuses it, and no row or active pointer is written for
        # it; the token the exchange cached stays, as #857 accepts by
        # refusing before the browser flow rather than deleting on refusal
        assert result.exit_code == 1
        assert "Only one credential per environment is allowed." in result.flat_stderr
        assert len(browser.opened) == 1
        assert list(seed.stored_prefs()) == [hidden_key]
        assert seed.active() is None
        assert seed.cached_keys() == [f"{_SAND_URL}|{CLIENT_ID}"]

    def test_a_hidden_row_at_the_same_key_is_repaired_by_the_login(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        browser: FakeBrowser,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        key = f"{_SAND_URL}|{CLIENT_ID}"
        _write_prefs(
            seed,
            {
                key: {
                    "schema_version": 1,
                    "environment": "sand",
                    "auth_base_override": _CUSTOM_AUTH,
                }
            },
        )

        with caplog.at_level(logging.WARNING, logger=_SDK_LOGGER):
            result = _login(
                sbplus, browser, "auth", "login", "--env", "sand", answers="y\n\n"
            )

        assert result.exit_code == 0, result.output
        assert seed.stored_prefs() == {
            key: {
                "schema_version": 1,
                "environment": "sand",
                "auth_base_override": None,
                "alias": "sand",
            }
        }


class TestLegacyFilename:
    """A pre-rename ``account_prefs.json`` is moved into place on first use."""

    def test_the_legacy_file_is_renamed_and_its_rows_migrated(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        cred = seed.without_prefs(api_base_of("sand"))
        legacy = seed.cache_dir / "account_prefs.json"
        legacy.write_text(
            json.dumps(
                {
                    cred.key: {
                        "schema_version": 1,
                        "environment": "sand",
                        "auth_base_override": None,
                    }
                }
            ),
            encoding="utf-8",
        )

        result = sbplus("auth", "list")

        assert result.exit_code == 0, result.output
        assert result.stdout.splitlines() == ["* sand"]
        assert not legacy.exists()
        assert seed.stored_prefs()[cred.key] == {
            "schema_version": 1,
            "environment": "sand",
            "auth_base_override": None,
            "alias": "sand",
        }
