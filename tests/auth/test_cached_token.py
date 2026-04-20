"""Tests for CachedToken dataclass."""

import time

import pytest

from smartbroker_plus_api._auth._token_cache._cached_token import (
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


class TestFromDictErrors:
    def test_wrong_schema_version_raises(self) -> None:
        raw = _make_token().to_dict()
        raw["schema_version"] = 99
        with pytest.raises(ValueError, match="schema_version"):
            CachedToken.from_dict(raw)

    def test_missing_schema_version_raises(self) -> None:
        raw = _make_token().to_dict()
        raw.pop("schema_version")
        with pytest.raises(ValueError, match="schema_version"):
            CachedToken.from_dict(raw)

    def test_missing_access_token_raises(self) -> None:
        raw = _make_token().to_dict()
        raw.pop("access_token")
        with pytest.raises(ValueError, match="access_token"):
            CachedToken.from_dict(raw)

    def test_missing_refresh_token_raises(self) -> None:
        raw = _make_token().to_dict()
        raw.pop("refresh_token")
        with pytest.raises(ValueError, match="refresh_token"):
            CachedToken.from_dict(raw)

    def test_missing_expires_at_raises(self) -> None:
        raw = _make_token().to_dict()
        raw.pop("expires_at")
        with pytest.raises(ValueError, match="expires_at"):
            CachedToken.from_dict(raw)
