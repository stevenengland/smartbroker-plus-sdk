"""Token caches written by earlier releases keep loading, without an issuer binding."""

import json
from dataclasses import fields, replace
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

    def test_an_unbound_write_is_v3_and_carries_the_session_expiry(self) -> None:
        written = CachedToken(
            access_token="a",
            refresh_token="r",
            expires_at=1_700_000_000.0,
            refresh_expires_at=1_702_000_000.0,
        ).to_dict()
        assert written["schema_version"] == 3
        assert written["refresh_expires_at"] == pytest.approx(1_702_000_000)


_ISSUER = "https://auth.example.test/realms/r"


def _bound_payload() -> dict[str, object]:
    return {
        "schema_version": 4,
        "access_token": "access",
        "refresh_token": "refresh",
        "expires_at": 1_700_000_000.0,
        "refresh_expires_at": None,
        "client_secret": "secret",  # pragma: allowlist secret
        "issuer": _ISSUER,
        "environment": None,
        "alias": "custom",
    }


class TestIssuerBinding:
    def test_a_v4_row_round_trips_its_issuer_binding(self, tmp_path: Path) -> None:
        loaded, written = _round_trip_through_file(tmp_path, _bound_payload())
        assert (loaded.issuer, loaded.environment, loaded.alias) == (
            _ISSUER,
            None,
            "custom",
        )
        assert written == _bound_payload()

    @pytest.mark.parametrize(
        "legacy",
        [
            pytest.param(_v2_payload(), id="v2"),
            pytest.param(_v3_payload_with_stale_two_factor(), id="v3"),
        ],
    )
    def test_a_legacy_row_loads_without_an_issuer(
        self, legacy: dict[str, object]
    ) -> None:
        restored = CachedToken.from_dict({**legacy, "issuer": _ISSUER})
        assert restored.issuer is None
        assert restored.alias is None

    def test_a_legacy_row_stays_unbound_when_saved_again(self, tmp_path: Path) -> None:
        _, written = _round_trip_through_file(tmp_path, _v2_payload())
        assert not {"issuer", "environment", "alias"} & written.keys()


# What the release before the issuer binding wrote for the same pair.
_EARLIER_RELEASE_V3_ROW = (
    '{"access_token": "access", "refresh_token": "refresh",'
    ' "expires_at": 1700000000.0, "refresh_expires_at": 1702000000.0,'
    ' "client_secret": "secret", "schema_version": 3}'  # pragma: allowlist secret
)


def _unbound_token() -> CachedToken:
    return CachedToken(
        access_token="access",
        refresh_token="refresh",
        expires_at=1_700_000_000.0,
        refresh_expires_at=1_702_000_000.0,
        client_secret="secret",  # pragma: allowlist secret
    )


class TestSchemaVersionFollowsTheBinding:
    def test_a_row_without_binding_data_is_written_as_the_earlier_release_wrote_it(
        self,
    ) -> None:
        assert json.dumps(_unbound_token().to_dict()) == _EARLIER_RELEASE_V3_ROW

    def test_a_caller_passing_schema_version_3_writes_the_same_row(self) -> None:
        token = replace(_unbound_token(), schema_version=3)
        assert json.dumps(token.to_dict()) == _EARLIER_RELEASE_V3_ROW

    def test_a_v3_file_is_written_back_byte_for_byte(self, tmp_path: Path) -> None:
        payload = json.loads(_EARLIER_RELEASE_V3_ROW)
        loaded, written = _round_trip_through_file(tmp_path, payload)
        assert loaded == _unbound_token()
        assert json.dumps(written) == _EARLIER_RELEASE_V3_ROW

    @pytest.mark.parametrize(
        "token",
        [
            pytest.param(replace(_unbound_token(), issuer=_ISSUER), id="issuer"),
            pytest.param(replace(_unbound_token(), environment="sand"), id="env"),
            pytest.param(replace(_unbound_token(), alias="custom"), id="alias"),
        ],
    )
    def test_any_binding_data_writes_a_v4_row(self, token: CachedToken) -> None:
        written = token.to_dict()
        assert written["schema_version"] == 4
        assert token.schema_version == 4
        assert {"issuer", "environment", "alias"} <= written.keys()
        assert CachedToken.from_dict(written) == token

    def test_the_schema_version_names_the_format_the_row_is_written_as(self) -> None:
        unbound = _unbound_token()
        bound = replace(unbound, issuer=_ISSUER, alias="custom")
        assert unbound.schema_version == 3
        assert bound.schema_version == 4
        assert replace(bound, issuer=None, alias=None).schema_version == 3

    def test_a_v4_row_whose_binding_is_empty_is_written_as_v3(
        self, tmp_path: Path
    ) -> None:
        payload = {
            **json.loads(_EARLIER_RELEASE_V3_ROW),
            "schema_version": 4,
            "issuer": None,
            "environment": None,
            "alias": None,
        }
        _, written = _round_trip_through_file(tmp_path, payload)
        assert json.dumps(written) == _EARLIER_RELEASE_V3_ROW
