"""Tests for AccountPreferences model and AccountPreferencesStore."""

import logging
import stat
import sys
from pathlib import Path

import pytest

from smartbroker_plus_sdk._auth._account_prefs import (
    AccountPreferences,
    AccountPreferencesStore,
)


class TestAccountPreferencesFromDict:
    def test_raises_type_error_when_schema_version_missing(self) -> None:
        with pytest.raises(TypeError):
            AccountPreferences.from_dict({"environment": "sand"})

    def test_raises_type_error_when_schema_version_wrong(self) -> None:
        with pytest.raises(TypeError):
            AccountPreferences.from_dict(
                {"schema_version": 2, "environment": "sand", "auth_base_override": None}
            )

    def test_raises_value_error_when_both_fields_none(self) -> None:
        with pytest.raises(ValueError):
            AccountPreferences.from_dict(
                {
                    "schema_version": 1,
                    "environment": None,
                    "auth_base_override": None,
                }
            )

    def test_raises_value_error_when_both_fields_set(self) -> None:
        with pytest.raises(ValueError):
            AccountPreferences.from_dict(
                {
                    "schema_version": 1,
                    "environment": "sand",
                    "auth_base_override": "https://sso.example.com/realms/x",
                }
            )

    def test_accepts_environment_only(self) -> None:
        prefs = AccountPreferences.from_dict(
            {"schema_version": 1, "environment": "prod", "auth_base_override": None}
        )
        assert prefs.environment == "prod"
        assert prefs.auth_base_override is None

    def test_accepts_auth_base_override_only(self) -> None:
        prefs = AccountPreferences.from_dict(
            {
                "schema_version": 1,
                "environment": None,
                "auth_base_override": "https://sso.example.com/realms/x",
            }
        )
        assert prefs.auth_base_override == "https://sso.example.com/realms/x"
        assert prefs.environment is None


class TestAccountPreferencesRoundTrip:
    def test_round_trip_environment(self) -> None:
        original = AccountPreferences(
            schema_version=1, environment="sand", auth_base_override=None
        )
        restored = AccountPreferences.from_dict(original.to_dict())
        assert restored == original

    def test_round_trip_auth_base_override(self) -> None:
        original = AccountPreferences(
            schema_version=1,
            environment=None,
            auth_base_override="https://sso.example.com/realms/test",
        )
        restored = AccountPreferences.from_dict(original.to_dict())
        assert restored == original

    def test_to_dict_includes_schema_version(self) -> None:
        prefs = AccountPreferences(
            schema_version=1, environment="prod", auth_base_override=None
        )
        assert prefs.to_dict()["schema_version"] == 1


class TestAccountPreferencesStoreLoad:
    def test_returns_none_for_missing_file(self, tmp_path: Path) -> None:
        store = AccountPreferencesStore(tmp_path)
        assert store.load("no-such-key") is None

    def test_returns_none_for_corrupt_json(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        store = AccountPreferencesStore(tmp_path)
        prefs_file = tmp_path / "account_prefs.json"
        prefs_file.write_text("{{not valid json")
        with caplog.at_level(logging.WARNING):
            assert store.load("any-key") is None
        assert "Corrupt account_prefs" in caplog.text

    def test_returns_none_for_missing_entry_key(self, tmp_path: Path) -> None:
        store = AccountPreferencesStore(tmp_path)
        prefs = AccountPreferences(
            schema_version=1, environment="sand", auth_base_override=None
        )
        store.save("key-a", prefs)
        assert store.load("key-b") is None

    def test_returns_none_for_malformed_entry(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        import json

        prefs_file = tmp_path / "account_prefs.json"
        prefs_file.parent.mkdir(parents=True, exist_ok=True)
        prefs_file.write_text(
            json.dumps({"some-key": {"schema_version": 99, "environment": "sand"}})
        )
        store = AccountPreferencesStore(tmp_path)
        with caplog.at_level(logging.WARNING):
            assert store.load("some-key") is None
        assert "Malformed account_prefs entry" in caplog.text


class TestAccountPreferencesStoreSave:
    def test_save_then_load_round_trips(self, tmp_path: Path) -> None:
        store = AccountPreferencesStore(tmp_path)
        prefs = AccountPreferences(
            schema_version=1, environment="prod", auth_base_override=None
        )
        store.save("mykey", prefs)
        loaded = store.load("mykey")
        assert loaded == prefs

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="POSIX file modes not enforced on Windows",
    )
    def test_save_creates_dir_with_0700(self, tmp_path: Path) -> None:
        cache_dir = tmp_path / "cache"
        store = AccountPreferencesStore(cache_dir)
        prefs = AccountPreferences(
            schema_version=1, environment="sand", auth_base_override=None
        )
        store.save("k", prefs)
        mode = stat.S_IMODE(cache_dir.stat().st_mode)
        assert mode == 0o700

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="POSIX file modes not enforced on Windows",
    )
    def test_save_creates_file_with_0600(self, tmp_path: Path) -> None:
        store = AccountPreferencesStore(tmp_path)
        prefs = AccountPreferences(
            schema_version=1, environment="sand", auth_base_override=None
        )
        store.save("k", prefs)
        prefs_file = tmp_path / "account_prefs.json"
        mode = stat.S_IMODE(prefs_file.stat().st_mode)
        assert mode == 0o600

    def test_second_save_updates_existing_entry(self, tmp_path: Path) -> None:
        store = AccountPreferencesStore(tmp_path)
        prefs_sand = AccountPreferences(
            schema_version=1, environment="sand", auth_base_override=None
        )
        prefs_prod = AccountPreferences(
            schema_version=1, environment="prod", auth_base_override=None
        )
        store.save("k", prefs_sand)
        store.save("k", prefs_prod)
        assert store.load("k") == prefs_prod

    def test_multiple_keys_stored_independently(self, tmp_path: Path) -> None:
        store = AccountPreferencesStore(tmp_path)
        prefs_a = AccountPreferences(
            schema_version=1, environment="sand", auth_base_override=None
        )
        prefs_b = AccountPreferences(
            schema_version=1, environment="prod", auth_base_override=None
        )
        store.save("key-a", prefs_a)
        store.save("key-b", prefs_b)
        assert store.load("key-a") == prefs_a
        assert store.load("key-b") == prefs_b


class TestAccountPreferencesAlias:
    def test_alias_defaults_to_none(self) -> None:
        prefs = AccountPreferences(
            schema_version=1, environment="sand", auth_base_override=None
        )
        assert prefs.alias is None

    def test_from_dict_without_alias_field_gives_none(self) -> None:
        prefs = AccountPreferences.from_dict(
            {"schema_version": 1, "environment": "sand", "auth_base_override": None}
        )
        assert prefs.alias is None

    def test_from_dict_with_alias_field_sets_it(self) -> None:
        prefs = AccountPreferences.from_dict(
            {
                "schema_version": 1,
                "environment": "sand",
                "auth_base_override": None,
                "alias": "my-label",
            }
        )
        assert prefs.alias == "my-label"

    def test_round_trip_preserves_alias(self) -> None:
        original = AccountPreferences(
            schema_version=1, environment="sand", auth_base_override=None, alias="dev"
        )
        restored = AccountPreferences.from_dict(original.to_dict())
        assert restored == original


class TestAccountPreferencesStoreSingletonGuard:
    def test_raises_when_second_sand_key_saved(self, tmp_path: Path) -> None:
        store = AccountPreferencesStore(tmp_path)
        store.save(
            "base-a|cid-a",
            AccountPreferences(
                schema_version=1, environment="sand", auth_base_override=None
            ),
        )
        with pytest.raises(ValueError):
            store.save(
                "base-b|cid-b",
                AccountPreferences(
                    schema_version=1, environment="sand", auth_base_override=None
                ),
            )

    def test_raises_when_second_prod_key_saved(self, tmp_path: Path) -> None:
        store = AccountPreferencesStore(tmp_path)
        store.save(
            "base-a|cid-a",
            AccountPreferences(
                schema_version=1, environment="prod", auth_base_override=None
            ),
        )
        with pytest.raises(ValueError):
            store.save(
                "base-b|cid-b",
                AccountPreferences(
                    schema_version=1, environment="prod", auth_base_override=None
                ),
            )

    def test_no_raise_when_overwriting_same_key(self, tmp_path: Path) -> None:
        store = AccountPreferencesStore(tmp_path)
        prefs = AccountPreferences(
            schema_version=1, environment="sand", auth_base_override=None
        )
        store.save("base-a|cid-a", prefs)
        store.save("base-a|cid-a", prefs)

    def test_no_raise_for_second_custom_account(self, tmp_path: Path) -> None:
        store = AccountPreferencesStore(tmp_path)
        store.save(
            "base-a|cid-a",
            AccountPreferences(
                schema_version=1,
                environment=None,
                auth_base_override="https://sso-a.example.com/realms/x",
            ),
        )
        store.save(
            "base-b|cid-b",
            AccountPreferences(
                schema_version=1,
                environment=None,
                auth_base_override="https://sso-b.example.com/realms/y",
            ),
        )
