"""Lazy legacy-alias migration in ``CredentialPreferencesStore.load_all()``.

Covers acceptance criteria AC6, AC7, AC8 of slice #400:

- AC6: a single legacy row (``alias=None``) is backfilled via
  ``derive_alias_from_base_url`` and the change is persisted to disk;
  the second call returns the same row and performs zero writes.
- AC7: collision suffixing assigns ``prod``, ``prod-2``, ``prod-3`` to
  successive legacy rows that derive to the same alias.
- AC8: exactly one stderr line per newly-derived alias on first load;
  subsequent loads in the same process emit nothing.
"""

import json
import logging
from pathlib import Path
from typing import Any

import pytest
from mockito import ANY, when

from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferences,
    CredentialPreferencesStore,
)

_SAND_BASE = "https://api.sand.paas.winning.wocio.de"
_PROD_BASE = "https://api.smartbrokerplus.de"
_SAND_KEY = f"{_SAND_BASE}|cid-1"
_PROD_KEY_A = f"{_PROD_BASE}|cid-a"
_PROD_KEY_B = f"{_PROD_BASE}|cid-b"
_PROD_KEY_C = f"{_PROD_BASE}|cid-c"
_PROD_KEY_2 = f"{_PROD_BASE}|cid-2"


def _legacy_row(environment: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "environment": environment,
        "auth_base_override": None,
        "alias": None,
    }


def _aliased_row(environment: str, alias: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "environment": environment,
        "auth_base_override": None,
        "alias": alias,
    }


def _write_prefs_file(tmp_path: Path, payload: dict[str, Any]) -> Path:
    prefs_file = tmp_path / "credential_prefs.json"
    prefs_file.write_text(json.dumps(payload), encoding="utf-8")
    return prefs_file


class TestLoadAllSingleLegacyRow:
    """AC6 — single legacy row, derive + persist + idempotent second call."""

    def test_returns_row_with_derived_alias(self, tmp_path: Path) -> None:
        _write_prefs_file(tmp_path, {_SAND_KEY: _legacy_row("sand")})
        store = CredentialPreferencesStore(tmp_path)
        rows = store.load_all()
        assert set(rows) == {_SAND_KEY}
        assert rows[_SAND_KEY].alias == "sand"

    def test_persists_derived_alias_to_disk(self, tmp_path: Path) -> None:
        prefs_file = _write_prefs_file(tmp_path, {_SAND_KEY: _legacy_row("sand")})
        store = CredentialPreferencesStore(tmp_path)
        store.load_all()
        raw = json.loads(prefs_file.read_text(encoding="utf-8"))
        assert raw[_SAND_KEY]["alias"] == "sand"

    def test_second_call_is_zero_write(self, tmp_path: Path) -> None:
        prefs_file = _write_prefs_file(tmp_path, {_SAND_KEY: _legacy_row("sand")})
        store = CredentialPreferencesStore(tmp_path)
        store.load_all()
        first_mtime = prefs_file.stat().st_mtime_ns
        store.load_all()
        assert prefs_file.stat().st_mtime_ns == first_mtime


class TestLoadAllCollisionSuffixing:
    """AC7 — same derived alias across rows yields ``prod``, ``prod-2``, ``prod-3``."""

    def test_two_legacy_prod_rows_yield_prod_and_prod_2(self, tmp_path: Path) -> None:
        _write_prefs_file(
            tmp_path,
            {
                _PROD_KEY_A: _legacy_row("prod"),
                _PROD_KEY_B: _legacy_row("prod"),
            },
        )
        store = CredentialPreferencesStore(tmp_path)
        rows = store.load_all()
        aliases = sorted(row.alias for row in rows.values() if row.alias is not None)
        assert aliases == ["prod", "prod-2"]

    def test_three_legacy_prod_rows_yield_prod_prod_2_prod_3(
        self, tmp_path: Path
    ) -> None:
        _write_prefs_file(
            tmp_path,
            {
                _PROD_KEY_A: _legacy_row("prod"),
                _PROD_KEY_B: _legacy_row("prod"),
                _PROD_KEY_C: _legacy_row("prod"),
            },
        )
        store = CredentialPreferencesStore(tmp_path)
        rows = store.load_all()
        aliases = sorted(row.alias for row in rows.values() if row.alias is not None)
        assert aliases == ["prod", "prod-2", "prod-3"]

    def test_suffix_skips_already_taken_alias(self, tmp_path: Path) -> None:
        """A legacy row whose derived alias collides with an existing aliased
        row gets the next free suffix."""
        _write_prefs_file(
            tmp_path,
            {
                _PROD_KEY_A: _aliased_row("prod", "prod"),
                _PROD_KEY_B: _legacy_row("prod"),
            },
        )
        store = CredentialPreferencesStore(tmp_path)
        rows = store.load_all()
        assert rows[_PROD_KEY_B].alias == "prod-2"


class TestLoadAllStderrNotice:
    """AC8 — one stderr line per newly derived alias on first load."""

    def test_emits_one_line_per_derived_alias(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _write_prefs_file(
            tmp_path,
            {
                _SAND_KEY: _legacy_row("sand"),
                _PROD_KEY_2: _legacy_row("prod"),
            },
        )
        store = CredentialPreferencesStore(tmp_path)
        store.load_all()
        err = capsys.readouterr().err
        notice_lines = [ln for ln in err.splitlines() if "migrated:" in ln]
        assert len(notice_lines) == 2
        assert any(_SAND_KEY in ln and "'sand'" in ln for ln in notice_lines)
        assert any(_PROD_KEY_2 in ln and "'prod'" in ln for ln in notice_lines)

    def test_notice_format_matches_spec(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _write_prefs_file(tmp_path, {_SAND_KEY: _legacy_row("sand")})
        store = CredentialPreferencesStore(tmp_path)
        store.load_all()
        err = capsys.readouterr().err.strip()
        assert err == f"migrated: {_SAND_KEY} → alias 'sand'"

    def test_subsequent_load_emits_nothing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _write_prefs_file(tmp_path, {_SAND_KEY: _legacy_row("sand")})
        store = CredentialPreferencesStore(tmp_path)
        store.load_all()
        capsys.readouterr()  # drain first-call notice
        store.load_all()
        assert capsys.readouterr().err == ""


class TestSingleKeyLoadSeesMigratedState:
    """``load`` presents the same migrated view as ``load_all``.

    Regression for #494: the single-key loader used to return the raw
    ``alias=None`` row, so callers reading one key at a time (the
    environment-singleton guard among them) decided against an
    unmigrated view while ``load_all`` migrated behind their back.
    """

    def test_returns_derived_alias_for_legacy_row(self, tmp_path: Path) -> None:
        _write_prefs_file(tmp_path, {_SAND_KEY: _legacy_row("sand")})
        store = CredentialPreferencesStore(tmp_path)

        pref = store.load(_SAND_KEY)

        assert pref is not None
        assert pref.alias == "sand"

    def test_persists_migration_triggered_by_single_key_load(
        self, tmp_path: Path
    ) -> None:
        prefs_file = _write_prefs_file(tmp_path, {_SAND_KEY: _legacy_row("sand")})
        store = CredentialPreferencesStore(tmp_path)

        store.load(_SAND_KEY)

        on_disk = json.loads(prefs_file.read_text(encoding="utf-8"))
        assert on_disk[_SAND_KEY]["alias"] == "sand"

    def test_announces_once_across_both_loaders(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _write_prefs_file(tmp_path, {_SAND_KEY: _legacy_row("sand")})
        store = CredentialPreferencesStore(tmp_path)

        store.load(_SAND_KEY)
        announced = capsys.readouterr().err
        store.load_all()

        assert f"migrated: {_SAND_KEY} → alias 'sand'" in announced
        assert capsys.readouterr().err == ""

    def test_missing_key_still_returns_none(self, tmp_path: Path) -> None:
        _write_prefs_file(tmp_path, {_SAND_KEY: _legacy_row("sand")})
        store = CredentialPreferencesStore(tmp_path)

        assert store.load(f"{_PROD_BASE}|absent") is None


class TestPersistFailureIsNonFatal:
    """A read stays a read when the migration write cannot land.

    The migration persists as a side effect of a load, so an unwritable
    cache directory — root-owned after a ``sudo`` invocation, a read-only
    mount, a full disk — would otherwise turn every read-only command
    (``auth list``, ``auth status``) into an error exit over a write it
    never asked for.
    """

    def test_load_all_returns_migrated_rows_when_write_fails(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        _write_prefs_file(tmp_path, {_SAND_KEY: _legacy_row("sand")})
        store = CredentialPreferencesStore(tmp_path)
        when(store)._write_store(ANY).thenRaise(OSError("read-only file system"))

        with caplog.at_level(logging.WARNING):
            rows = store.load_all()

        assert rows[_SAND_KEY].alias == "sand"
        assert "Could not persist migrated aliases" in caplog.text

    def test_load_returns_migrated_row_when_write_fails(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        _write_prefs_file(tmp_path, {_SAND_KEY: _legacy_row("sand")})
        store = CredentialPreferencesStore(tmp_path)
        when(store)._write_store(ANY).thenRaise(OSError("read-only file system"))

        with caplog.at_level(logging.WARNING):
            pref = store.load(_SAND_KEY)

        assert pref is not None
        assert pref.alias == "sand"

    def test_save_still_propagates_write_failures(self, tmp_path: Path) -> None:
        """Only the migration write is best-effort; an asked-for write is not."""
        store = CredentialPreferencesStore(tmp_path)
        when(store)._write_store(ANY).thenRaise(OSError("read-only file system"))

        with pytest.raises(OSError):
            store.save(
                _SAND_KEY,
                CredentialPreferences(
                    schema_version=1,
                    environment="sand",
                    auth_base_override=None,
                    alias="sand",
                ),
            )


class TestLoadAllAlreadyMigrated:
    """Already-aliased rows: no derivation, no writes, no stderr."""

    def test_no_writes_when_all_rows_have_aliases(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        prefs_file = _write_prefs_file(
            tmp_path, {_SAND_KEY: _aliased_row("sand", "sand")}
        )
        store = CredentialPreferencesStore(tmp_path)
        mtime_before = prefs_file.stat().st_mtime_ns
        store.load_all()
        assert prefs_file.stat().st_mtime_ns == mtime_before
        assert capsys.readouterr().err == ""

    def test_empty_store_returns_empty(self, tmp_path: Path) -> None:
        store = CredentialPreferencesStore(tmp_path)
        assert store.load_all() == {}
