"""Token caches written by earlier releases keep loading, and stay on v3."""

import json
from dataclasses import fields
from pathlib import Path

import pytest

from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk import FileTokenCache


def _v2_payload() -> dict[str, object]:
    return {
        "schema_version": 2,
        "access_token": "access",
        "refresh_token": "refresh",
        "expires_at": 1_700_000_000.0,
        "refresh_expires_at": None,
        "client_secret": None,
    }


def _v3_payload_with_stale_two_factor() -> dict[str, object]:
    return {
        "schema_version": 3,
        "access_token": "access",
        "refresh_token": "refresh",
        "expires_at": 1_700_000_000.0,
        "refresh_expires_at": 1_702_000_000.0,
        "client_secret": None,
        "two_factor": {
            "id": "64aedd1b-0fbb-4304-83cb-f4bbb43e5d4d",
            "status": "APPROVED",
            "iat": 1_727_798_768,
            "exp": 1_727_800_568,
        },
    }


def _round_trip_through_file(
    tmp_path: Path, payload: dict[str, object]
) -> tuple[CachedToken, dict[str, object]]:
    store_path = tmp_path / "tokens.json"
    store_path.write_text(json.dumps({"key": payload}), encoding="utf-8")
    cache = FileTokenCache(tmp_path)
    loaded = cache.load("key")
    assert loaded is not None
    cache.save("key", loaded)
    on_disk = json.loads(store_path.read_text(encoding="utf-8"))
    return loaded, on_disk["key"]


class TestStaleTwoFactorRecord:
    def test_v3_file_with_two_factor_key_loads(self, tmp_path: Path) -> None:
        loaded, _ = _round_trip_through_file(
            tmp_path, _v3_payload_with_stale_two_factor()
        )
        assert loaded.access_token == "access"
        assert loaded.refresh_expires_at == pytest.approx(1_702_000_000)

    def test_next_save_writes_v3_without_the_two_factor_key(
        self, tmp_path: Path
    ) -> None:
        _, written = _round_trip_through_file(
            tmp_path, _v3_payload_with_stale_two_factor()
        )
        assert written["schema_version"] == 3
        assert "two_factor" not in written

    def test_malformed_stale_record_is_ignored_too(self) -> None:
        payload = _v3_payload_with_stale_two_factor()
        payload["two_factor"] = "not an object"
        restored = CachedToken.from_dict(payload)
        assert restored.refresh_token == "refresh"

    def test_cached_token_has_no_two_factor_field(self) -> None:
        assert "two_factor" not in {field.name for field in fields(CachedToken)}


class TestOlderSchemas:
    def test_v2_payload_loads(self) -> None:
        restored = CachedToken.from_dict(_v2_payload())
        assert restored.access_token == "access"
        assert restored.refresh_token == "refresh"

    def test_v2_file_saves_as_v3(self, tmp_path: Path) -> None:
        _, written = _round_trip_through_file(tmp_path, _v2_payload())
        assert written["schema_version"] == 3
        assert "two_factor" not in written

    def test_current_write_is_v3_and_carries_the_session_expiry(self) -> None:
        written = CachedToken(
            access_token="a",
            refresh_token="r",
            expires_at=1_700_000_000.0,
            refresh_expires_at=1_702_000_000.0,
        ).to_dict()
        assert written["schema_version"] == 3
        assert written["refresh_expires_at"] == pytest.approx(1_702_000_000)
