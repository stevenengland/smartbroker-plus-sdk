import logging
from pathlib import Path

import pytest

from smartbroker_plus_sdk._auth._active_account._active_account import ActiveAccount
from smartbroker_plus_sdk._auth._active_account._active_account_store import (
    ActiveAccountStore,
)


def test_round_trip(tmp_path: Path) -> None:
    store = ActiveAccountStore(tmp_path)
    account = ActiveAccount(base_url="https://example.com", client_id="cid")
    store.save(account)
    loaded = store.load()
    assert loaded == account


def test_load_missing_returns_none(tmp_path: Path) -> None:
    store = ActiveAccountStore(tmp_path)
    assert store.load() is None


def test_load_corrupt_returns_none(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = ActiveAccountStore(tmp_path)
    (tmp_path / "active_account.json").write_text("not json!", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        assert store.load() is None
    assert "Corrupt active account file" in caplog.text


def test_clear_idempotent(tmp_path: Path) -> None:
    store = ActiveAccountStore(tmp_path)
    store.clear()
    account = ActiveAccount(base_url="https://example.com", client_id="cid")
    store.save(account)
    store.clear()
    assert store.load() is None
    store.clear()


def test_creates_dir_if_missing(tmp_path: Path) -> None:
    nested = tmp_path / "sub" / "dir"
    store = ActiveAccountStore(nested)
    account = ActiveAccount(base_url="https://example.com", client_id="cid")
    store.save(account)
    assert store.load() == account
