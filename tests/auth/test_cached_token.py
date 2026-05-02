"""Tests for CachedToken dataclass."""

import time

import pytest

from smartbroker_plus_sdk._auth._token_cache._cached_token import (
    CachedToken,
)


def _make_token(
    expires_at: float = 1_700_000_000.0,
    refresh_expires_at: float = -1.0,
) -> CachedToken:
    return CachedToken(
        access_token="access",
        refresh_token="refresh",
        expires_at=expires_at,
        refresh_expires_at=refresh_expires_at if refresh_expires_at >= 0 else None,
    )


class TestRoundTrip:
    def test_to_dict_and_from_dict_produce_equal_token(self) -> None:
        original = _make_token(
            expires_at=1_700_000_000.0,
            refresh_expires_at=1_700_003_600.0,
        )
        restored = CachedToken.from_dict(original.to_dict())
        assert restored == original

    def test_round_trip_without_refresh_expires_at(self) -> None:
        original = CachedToken(
            access_token="a",
            refresh_token="r",
            expires_at=1_700_000_000.0,
        )
        restored = CachedToken.from_dict(original.to_dict())
        assert restored == original
        assert restored.refresh_expires_at is None

    def test_round_trip_preserves_client_secret(self) -> None:
        original = CachedToken(
            access_token="a",
            refresh_token="r",
            expires_at=1_700_000_000.0,
            client_secret="secret_value",
        )
        restored = CachedToken.from_dict(original.to_dict())
        assert restored.client_secret == "secret_value"

    def test_client_secret_defaults_to_none(self) -> None:
        token = CachedToken(
            access_token="a",
            refresh_token="r",
            expires_at=1_700_000_000.0,
        )
        assert token.client_secret is None


class TestIsExpired:
    def test_fresh_token_is_not_expired(self) -> None:
        token = _make_token(expires_at=time.time() + 3600)
        assert token.is_expired() is False

    def test_stale_token_is_expired(self) -> None:
        token = _make_token(expires_at=time.time() - 100)
        assert token.is_expired() is True

    def test_explicit_now_before_expiry(self) -> None:
        token = _make_token(expires_at=2_000_000_000.0)
        assert token.is_expired(now=1_000_000_000.0) is False

    def test_explicit_now_after_expiry(self) -> None:
        token = _make_token(expires_at=1_000_000_000.0)
        assert token.is_expired(now=2_000_000_000.0) is True

    def test_safety_margin_triggers_early_expiry(self) -> None:
        token = _make_token(expires_at=1_000_000_100.0)
        assert token.is_expired(now=1_000_000_050.0, safety_margin=60.0) is True

    def test_zero_safety_margin(self) -> None:
        no_margin = 1e-10
        token = _make_token(expires_at=1_000_000_100.0)
        assert token.is_expired(now=1_000_000_099.0, safety_margin=no_margin) is False
        assert token.is_expired(now=1_000_000_100.0, safety_margin=no_margin) is True


_FROM_DICT_ERROR_CASES = [
    ("wrong_schema_version", {"schema_version": 99}, "schema_version"),
    ("missing_schema_version", None, "schema_version"),
    ("missing_access_token", None, "access_token"),
    ("missing_refresh_token", None, "refresh_token"),
    ("missing_expires_at", None, "expires_at"),
]


@pytest.mark.parametrize("field,override,match", _FROM_DICT_ERROR_CASES)
def test_from_dict_raises_for_invalid_input(
    field: str, override: object, match: str
) -> None:
    raw = _make_token().to_dict()
    if override is None:
        raw.pop(field.replace("missing_", ""))
    else:
        raw[field.replace("wrong_", "")] = override
    with pytest.raises(ValueError, match=match):
        CachedToken.from_dict(raw)
