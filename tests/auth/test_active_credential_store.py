"""Tests for ActiveCredential model and ActiveCredentialStore.

Renamed from ``test_active_account_store.py`` (PRD #397). The on-disk
filename (``active_account.json``) is preserved for backward
compatibility — see AC6: pre-slice files keep loading after the rename.
"""

import logging
from pathlib import Path

import pytest

from smartbroker_plus_sdk._auth._active_credential._active_credential import (
    ActiveCredential,
)
from smartbroker_plus_sdk._auth._active_credential._active_credential_store import (
    ActiveCredentialStore,
)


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
    (tmp_path / "active_account.json").write_text("not json!", encoding="utf-8")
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


class TestLegacyActiveAccountFileLoadsUnderRenamedClass:
    """AC6 — existing ``active_account.json`` files written before this slice
    load successfully under the renamed ``ActiveCredentialStore``.
    """

    def test_load_succeeds_for_pre_slice_file(self, tmp_path: Path) -> None:
        import json

        legacy_file = tmp_path / "active_account.json"
        legacy_file.write_text(
            json.dumps({"base_url": "https://api.example.com", "client_id": "cid-1"})
        )
        store = ActiveCredentialStore(tmp_path)
        loaded = store.load()
        assert loaded is not None
        assert loaded.base_url == "https://api.example.com"
        assert loaded.client_id == "cid-1"
