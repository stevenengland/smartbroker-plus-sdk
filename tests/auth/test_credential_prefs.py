"""Tests for CredentialPreferences model and CredentialPreferencesStore.

Renamed from ``test_account_prefs.py`` (PRD #397). The on-disk filename
was renamed from ``account_prefs.json`` to ``credential_prefs.json`` as
part of the PRD #397 cleanup; the store performs a one-shot
``os.rename`` migration on first init when a legacy file is present.
The JSON shape is unchanged.
"""

import json
import logging
import stat
import sys
from pathlib import Path

import pytest

from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferences,
    CredentialPreferencesStore,
)


class TestCredentialPreferencesFromDict:
    def test_raises_type_error_when_schema_version_missing(self) -> None:
        with pytest.raises(TypeError):
            CredentialPreferences.from_dict({"environment": "sand"})

    def test_raises_type_error_when_schema_version_wrong(self) -> None:
        with pytest.raises(TypeError):
            CredentialPreferences.from_dict(
                {"schema_version": 2, "environment": "sand", "auth_base_override": None}
            )

    def test_raises_value_error_when_both_fields_none(self) -> None:
        with pytest.raises(ValueError):
            CredentialPreferences.from_dict(
                {
                    "schema_version": 1,
                    "environment": None,
                    "auth_base_override": None,
                }
            )

    def test_raises_value_error_when_both_fields_set(self) -> None:
        with pytest.raises(ValueError):
            CredentialPreferences.from_dict(
                {
                    "schema_version": 1,
                    "environment": "sand",
                    "auth_base_override": "https://sso.example.com/realms/x",
                }
            )

    def test_accepts_environment_only(self) -> None:
        prefs = CredentialPreferences.from_dict(
            {"schema_version": 1, "environment": "prod", "auth_base_override": None}
        )
        assert prefs.environment == "prod"
        assert prefs.auth_base_override is None

    def test_accepts_auth_base_override_only(self) -> None:
        prefs = CredentialPreferences.from_dict(
            {
                "schema_version": 1,
                "environment": None,
                "auth_base_override": "https://sso.example.com/realms/x",
            }
        )
        assert prefs.auth_base_override == "https://sso.example.com/realms/x"
        assert prefs.environment is None


class TestCredentialPreferencesRoundTrip:
    def test_round_trip_environment(self) -> None:
        original = CredentialPreferences(
            schema_version=1, environment="sand", auth_base_override=None
        )
        restored = CredentialPreferences.from_dict(original.to_dict())
        assert restored == original

    def test_round_trip_auth_base_override(self) -> None:
        original = CredentialPreferences(
            schema_version=1,
            environment=None,
            auth_base_override="https://sso.example.com/realms/test",
        )
        restored = CredentialPreferences.from_dict(original.to_dict())
        assert restored == original

    def test_to_dict_includes_schema_version(self) -> None:
        prefs = CredentialPreferences(
            schema_version=1, environment="prod", auth_base_override=None
        )
        assert prefs.to_dict()["schema_version"] == 1


class TestCredentialPreferencesStoreLoad:
    def test_returns_none_for_missing_file(self, tmp_path: Path) -> None:
        store = CredentialPreferencesStore(tmp_path)
        assert store.load("no-such-key") is None

    def test_returns_none_for_corrupt_json(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        store = CredentialPreferencesStore(tmp_path)
        prefs_file = tmp_path / "credential_prefs.json"
        prefs_file.write_text("{{not valid json", encoding="utf-8")
        with caplog.at_level(logging.WARNING):
            assert store.load("any-key") is None
        assert "Corrupt credential_prefs" in caplog.text

    def test_returns_none_for_missing_entry_key(self, tmp_path: Path) -> None:
        store = CredentialPreferencesStore(tmp_path)
        prefs = CredentialPreferences(
            schema_version=1, environment="sand", auth_base_override=None
        )
        store.save("key-a", prefs)
        assert store.load("key-b") is None

    def test_returns_none_for_malformed_entry(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        prefs_file = tmp_path / "credential_prefs.json"
        prefs_file.parent.mkdir(parents=True, exist_ok=True)
        prefs_file.write_text(
            json.dumps({"some-key": {"schema_version": 99, "environment": "sand"}}),
            encoding="utf-8",
        )
        store = CredentialPreferencesStore(tmp_path)
        with caplog.at_level(logging.WARNING):
            assert store.load("some-key") is None
        assert "Malformed credential_prefs entry" in caplog.text


class TestCredentialPreferencesStoreSave:
    def test_save_then_load_round_trips(self, tmp_path: Path) -> None:
        store = CredentialPreferencesStore(tmp_path)
        prefs = CredentialPreferences(
            schema_version=1, environment="prod", auth_base_override=None, alias="mine"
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
        store = CredentialPreferencesStore(cache_dir)
        prefs = CredentialPreferences(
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
        store = CredentialPreferencesStore(tmp_path)
        prefs = CredentialPreferences(
            schema_version=1, environment="sand", auth_base_override=None
        )
        store.save("k", prefs)
        prefs_file = tmp_path / "credential_prefs.json"
        mode = stat.S_IMODE(prefs_file.stat().st_mode)
        assert mode == 0o600

    def test_second_save_updates_existing_entry(self, tmp_path: Path) -> None:
        store = CredentialPreferencesStore(tmp_path)
        prefs_sand = CredentialPreferences(
            schema_version=1, environment="sand", auth_base_override=None, alias="s"
        )
        prefs_prod = CredentialPreferences(
            schema_version=1, environment="prod", auth_base_override=None, alias="p"
        )
        store.save("k", prefs_sand)
        store.save("k", prefs_prod)
        assert store.load("k") == prefs_prod

    def test_multiple_keys_stored_independently(self, tmp_path: Path) -> None:
        store = CredentialPreferencesStore(tmp_path)
        prefs_a = CredentialPreferences(
            schema_version=1, environment="sand", auth_base_override=None, alias="a"
        )
        prefs_b = CredentialPreferences(
            schema_version=1, environment="prod", auth_base_override=None, alias="b"
        )
        store.save("key-a", prefs_a)
        store.save("key-b", prefs_b)
        assert store.load("key-a") == prefs_a
        assert store.load("key-b") == prefs_b


class TestCredentialPreferencesAlias:
    def test_alias_defaults_to_none(self) -> None:
        prefs = CredentialPreferences(
            schema_version=1, environment="sand", auth_base_override=None
        )
        assert prefs.alias is None

    def test_from_dict_without_alias_field_gives_none(self) -> None:
        prefs = CredentialPreferences.from_dict(
            {"schema_version": 1, "environment": "sand", "auth_base_override": None}
        )
        assert prefs.alias is None

    def test_from_dict_with_alias_field_sets_it(self) -> None:
        prefs = CredentialPreferences.from_dict(
            {
                "schema_version": 1,
                "environment": "sand",
                "auth_base_override": None,
                "alias": "my-label",
            }
        )
        assert prefs.alias == "my-label"

    def test_round_trip_preserves_alias(self) -> None:
        original = CredentialPreferences(
            schema_version=1, environment="sand", auth_base_override=None, alias="dev"
        )
        restored = CredentialPreferences.from_dict(original.to_dict())
        assert restored == original


class TestCredentialPreferencesStoreSingletonGuard:
    def test_raises_when_second_sand_key_saved(self, tmp_path: Path) -> None:
        store = CredentialPreferencesStore(tmp_path)
        store.save(
            "base-a|cid-a",
            CredentialPreferences(
                schema_version=1, environment="sand", auth_base_override=None
            ),
        )
        with pytest.raises(ValueError):
            store.save(
                "base-b|cid-b",
                CredentialPreferences(
                    schema_version=1, environment="sand", auth_base_override=None
                ),
            )

    def test_raises_when_second_prod_key_saved(self, tmp_path: Path) -> None:
        store = CredentialPreferencesStore(tmp_path)
        store.save(
            "base-a|cid-a",
            CredentialPreferences(
                schema_version=1, environment="prod", auth_base_override=None
            ),
        )
        with pytest.raises(ValueError):
            store.save(
                "base-b|cid-b",
                CredentialPreferences(
                    schema_version=1, environment="prod", auth_base_override=None
                ),
            )

    def test_no_raise_when_overwriting_same_key(self, tmp_path: Path) -> None:
        store = CredentialPreferencesStore(tmp_path)
        prefs = CredentialPreferences(
            schema_version=1, environment="sand", auth_base_override=None
        )
        store.save("base-a|cid-a", prefs)
        store.save("base-a|cid-a", prefs)

    def test_no_raise_for_second_custom_credential(self, tmp_path: Path) -> None:
        store = CredentialPreferencesStore(tmp_path)
        store.save(
            "base-a|cid-a",
            CredentialPreferences(
                schema_version=1,
                environment=None,
                auth_base_override="https://sso-a.example.com/realms/x",
            ),
        )
        store.save(
            "base-b|cid-b",
            CredentialPreferences(
                schema_version=1,
                environment=None,
                auth_base_override="https://sso-b.example.com/realms/y",
            ),
        )


class TestLegacyAccountPrefsFileMigratesToNewName:
    """Legacy ``account_prefs.json`` files written before the PRD #397
    cleanup are renamed in place to ``credential_prefs.json`` on first
    store init, and continue to load under the new filename.
    """

    def test_legacy_file_loads_and_is_renamed(self, tmp_path: Path) -> None:
        # Write a file in the legacy byte format (alias absent — typical of pre-rename data).
        legacy_file = tmp_path / "account_prefs.json"
        legacy_file.write_text(
            json.dumps(
                {
                    "https://x|y": {
                        "schema_version": 1,
                        "environment": "sand",
                        "auth_base_override": None,
                    }
                }
            ),
            encoding="utf-8",
        )
        store = CredentialPreferencesStore(tmp_path)
        loaded = store.load("https://x|y")
        assert loaded is not None
        assert loaded.environment == "sand"
        assert loaded.auth_base_override is None
        assert loaded.alias == "x"  # backfilled on read from the key's host
        assert not legacy_file.exists()
        assert (tmp_path / "credential_prefs.json").exists()
