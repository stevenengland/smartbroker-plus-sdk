"""Tests for ActiveCredential model and ActiveCredentialStore.

Renamed from ``test_active_account_store.py`` (PRD old#397). The on-disk
filename was renamed from ``active_account.json`` to
``active_credential.json`` as part of the PRD old#397 cleanup; the store
performs a one-shot ``os.rename`` migration on first init when a legacy
file is present.
"""

import logging
from pathlib import Path

import pytest

from smartbroker_plus_sdk import ActiveCredential
from smartbroker_plus_sdk import ActiveCredentialStore


def test_round_trip(tmp_path: Path) -> None:
    store = ActiveCredentialStore(tmp_path)
    credential = ActiveCredential(base_url="https://example.com", client_id="cid")
    store.save(credential)
    loaded = store.load()
    assert loaded == credential


def test_load_missing_returns_none(tmp_path: Path) -> None:
    store = ActiveCredentialStore(tmp_path)
    assert store.load() is None


def test_load_corrupt_returns_none(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = ActiveCredentialStore(tmp_path)
    (tmp_path / "active_credential.json").write_text("not json!", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        assert store.load() is None
    assert "Corrupt active credential file" in caplog.text


def test_clear_idempotent(tmp_path: Path) -> None:
    store = ActiveCredentialStore(tmp_path)
    store.clear()
    credential = ActiveCredential(base_url="https://example.com", client_id="cid")
    store.save(credential)
    store.clear()
    assert store.load() is None
    store.clear()


def test_creates_dir_if_missing(tmp_path: Path) -> None:
    nested = tmp_path / "sub" / "dir"
    store = ActiveCredentialStore(nested)
    credential = ActiveCredential(base_url="https://example.com", client_id="cid")
    store.save(credential)
    assert store.load() == credential


class TestLegacyActiveAccountFileMigratesToNewName:
    """Legacy ``active_account.json`` files written before the PRD old#397
    cleanup are renamed in place to ``active_credential.json`` on first
    store init, and continue to load under the new filename.
    """

    def test_legacy_file_loads_and_is_renamed(self, tmp_path: Path) -> None:
        import json

        legacy_file = tmp_path / "active_account.json"
        legacy_file.write_text(
            json.dumps({"base_url": "https://api.example.com", "client_id": "cid-1"}),
            encoding="utf-8",
        )
        store = ActiveCredentialStore(tmp_path)
        loaded = store.load()
        assert loaded is not None
        assert loaded.base_url == "https://api.example.com"
        assert loaded.client_id == "cid-1"
        assert not legacy_file.exists()
        assert (tmp_path / "active_credential.json").exists()

    def test_new_file_wins_when_both_exist(self, tmp_path: Path) -> None:
        import json

        (tmp_path / "active_account.json").write_text(
            json.dumps({"base_url": "https://legacy.example.com", "client_id": "old"}),
            encoding="utf-8",
        )
        (tmp_path / "active_credential.json").write_text(
            json.dumps({"base_url": "https://new.example.com", "client_id": "new"}),
            encoding="utf-8",
        )
        store = ActiveCredentialStore(tmp_path)
        loaded = store.load()
        assert loaded is not None
        assert loaded.base_url == "https://new.example.com"
        assert loaded.client_id == "new"
        # legacy file untouched so the operator can inspect.
        assert (tmp_path / "active_account.json").exists()


def test_a_cleared_pointer_stays_cleared_beside_a_legacy_file(tmp_path: Path) -> None:
    import json

    (tmp_path / "active_account.json").write_text(
        json.dumps({"base_url": "https://legacy.example.com", "client_id": "old"}),
        encoding="utf-8",
    )
    store = ActiveCredentialStore(tmp_path)
    store.save(ActiveCredential(base_url="https://new.example.com", client_id="new"))
    (tmp_path / "active_account.json").write_text(
        json.dumps({"base_url": "https://legacy.example.com", "client_id": "old"}),
        encoding="utf-8",
    )

    store.clear()

    assert store.load() is None


def test_the_store_offers_no_migration_step(tmp_path: Path) -> None:
    assert not hasattr(ActiveCredentialStore(tmp_path), "rename_legacy_file")
