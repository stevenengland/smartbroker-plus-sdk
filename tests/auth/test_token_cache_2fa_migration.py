"""Tests for v2 → v3 token-cache schema migration and CachedTwoFactorToken."""

import json
from pathlib import Path

from smartbroker_plus_sdk._auth._token_cache._cached_token import (
    CachedToken,
    CachedTwoFactorToken,
)
from smartbroker_plus_sdk._auth._token_cache._file_token_cache import (
    FileTokenCache,
)


def _v2_payload() -> dict[str, object]:
    return {
        "schema_version": 2,
        "access_token": "access",
        "refresh_token": "refresh",
        "expires_at": 1_700_000_000.0,
        "refresh_expires_at": None,
        "client_secret": None,
    }


class TestCachedTwoFactorToken:
    def test_round_trip_as_nested_field(self) -> None:
        nested = CachedTwoFactorToken(
            id="64aedd1b-0fbb-4304-83cb-f4bbb43e5d4d",
            status="PENDING",
            iat=1_727_798_768,
            exp=1_727_800_568,
        )
        original = CachedToken(
            access_token="access",
            refresh_token="refresh",
            expires_at=1_700_000_000.0,
            two_factor=nested,
        )
        restored = CachedToken.from_dict(original.to_dict())
        assert restored == original
        assert restored.two_factor == nested

    def test_two_factor_defaults_to_none(self) -> None:
        token = CachedToken(
            access_token="a",
            refresh_token="r",
            expires_at=1_700_000_000.0,
        )
        assert token.two_factor is None


class TestSchemaMigration:
    def test_v2_payload_reads_with_two_factor_none(self) -> None:
        restored = CachedToken.from_dict(_v2_payload())
        assert restored.two_factor is None
        assert restored.access_token == "access"
        assert restored.refresh_token == "refresh"

    def test_v2_to_v3_round_trip_persists_v3(self) -> None:
        restored = CachedToken.from_dict(_v2_payload())
        out = restored.to_dict()
        assert out["schema_version"] == 3
        assert out["two_factor"] is None

    def test_file_cache_v2_then_save_writes_v3(self, tmp_path: Path) -> None:
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()
        store_path = cache_dir / "tokens.json"
        store_path.write_text(
            json.dumps({"key": _v2_payload()}),
            encoding="utf-8",
        )

        cache = FileTokenCache(cache_dir)
        loaded = cache.load("key")
        assert loaded is not None
        assert loaded.two_factor is None

        cache.save("key", loaded)

        on_disk = json.loads(store_path.read_text(encoding="utf-8"))
        assert on_disk["key"]["schema_version"] == 3
        assert on_disk["key"]["two_factor"] is None
