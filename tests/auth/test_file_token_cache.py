"""Tests for FileTokenCache."""

import json
import logging
import os
import sys
from pathlib import Path

import pytest

from smartbroker_plus_sdk._auth._token_cache._cached_token import (
    CachedToken,
)
from smartbroker_plus_sdk._auth._token_cache._file_token_cache import (
    FileTokenCache,
)


def _make_token(suffix: str = "") -> CachedToken:
    return CachedToken(
        access_token="access{0}".format(suffix),
        refresh_token="refresh{0}".format(suffix),
        expires_at=1_700_000_000.0,
    )


class TestSaveLoadRoundTrip:
    def test_save_then_load_returns_same_token(
        self,
        tmp_path: Path,
    ) -> None:
        cache = FileTokenCache(tmp_path)
        token = _make_token()
        cache.save("k1", token)
        loaded = cache.load("k1")
        assert loaded == token

    def test_multiple_keys_coexist(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save("a", _make_token("_a"))
        cache.save("b", _make_token("_b"))
        assert cache.load("a") == _make_token("_a")
        assert cache.load("b") == _make_token("_b")


class TestLoadEdgeCases:
    def test_load_missing_file_returns_none(
        self,
        tmp_path: Path,
    ) -> None:
        cache = FileTokenCache(tmp_path)
        assert cache.load("missing") is None

    def test_load_missing_key_returns_none(
        self,
        tmp_path: Path,
    ) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save("other", _make_token())
        assert cache.load("nonexistent") is None

    def test_load_corrupt_json_returns_none(
        self,
        tmp_path: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        (tmp_path / "tokens.json").write_text(
            "{{{invalid",
            encoding="utf-8",
        )
        cache = FileTokenCache(tmp_path)
        with caplog.at_level(logging.WARNING):
            assert cache.load("any") is None
        assert "Corrupt token cache" in caplog.text

    def test_load_schema_version_mismatch_returns_none(
        self,
        tmp_path: Path,
    ) -> None:
        bad_entry = _make_token().to_dict()
        bad_entry["schema_version"] = 99
        (tmp_path / "tokens.json").write_text(
            json.dumps({"k": bad_entry}),
            encoding="utf-8",
        )
        cache = FileTokenCache(tmp_path)
        assert cache.load("k") is None


class TestDelete:
    def test_delete_removes_key(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save("k1", _make_token())
        cache.delete("k1")
        assert cache.load("k1") is None

    def test_delete_missing_key_is_idempotent(
        self,
        tmp_path: Path,
    ) -> None:
        cache = FileTokenCache(tmp_path)
        cache.delete("never_existed")

    def test_delete_missing_key_on_nonempty_file(
        self,
        tmp_path: Path,
    ) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save("a", _make_token())
        cache.delete("b")
        assert cache.load("a") is not None


class TestKeys:
    def test_keys_lists_saved_entries(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save("x", _make_token())
        cache.save("y", _make_token())
        assert sorted(cache.keys()) == ["x", "y"]

    def test_keys_empty_when_no_file(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        assert cache.keys() == []


class TestDirectoryAndFilePermissions:
    def test_directory_created_if_missing(
        self,
        tmp_path: Path,
    ) -> None:
        subdir = tmp_path / "nested" / "cache"
        cache = FileTokenCache(subdir)
        cache.save("k", _make_token())
        assert subdir.is_dir()

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="POSIX file modes not enforced on Windows",
    )
    def test_directory_mode_is_0700(self, tmp_path: Path) -> None:
        subdir = tmp_path / "new_dir"
        cache = FileTokenCache(subdir)
        cache.save("k", _make_token())
        actual = subdir.stat().st_mode & 0o777
        assert actual == 0o700

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="POSIX file modes not enforced on Windows",
    )
    def test_file_mode_is_0600(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save("k", _make_token())
        token_file = tmp_path / "tokens.json"
        actual = os.stat(token_file).st_mode & 0o777
        assert actual == 0o600

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="POSIX file modes not enforced on Windows",
    )
    def test_preexisting_directory_mode_corrected_to_0700(
        self,
        tmp_path: Path,
    ) -> None:
        subdir = tmp_path / "cache"
        subdir.mkdir(mode=0o755)
        assert subdir.stat().st_mode & 0o777 == 0o755
        cache = FileTokenCache(subdir)
        cache.save("k", _make_token())
        assert subdir.stat().st_mode & 0o777 == 0o700
