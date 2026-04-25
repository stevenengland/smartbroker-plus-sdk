"""Tests for NullTokenCache."""

from smartbroker_plus_sdk._auth._token_cache._cached_token import (
    CachedToken,
)
from smartbroker_plus_sdk._auth._token_cache._null_token_cache import (
    NullTokenCache,
)


def _make_token() -> CachedToken:
    return CachedToken(
        access_token="a",
        refresh_token="r",
        expires_at=1_700_000_000.0,
    )


class TestNullTokenCache:
    def test_load_returns_none(self) -> None:
        assert NullTokenCache().load("any") is None

    def test_save_is_noop(self) -> None:
        cache = NullTokenCache()
        cache.save("k", _make_token())
        assert cache.load("k") is None

    def test_delete_is_noop(self) -> None:
        NullTokenCache().delete("k")

    def test_keys_returns_empty_list(self) -> None:
        assert NullTokenCache().keys() == []
