"""Tests for seeding and snapshotting OAuth client token state."""

# Exercises internal OAuth layer; retains internal imports per public-surface exception rule (see issue #45).

import time
from typing import cast

import httpx
import pytest
from mockito import mock, when

from .conftest import make_async_oauth_client, make_oauth_client


class TestOAuthSeedTokens:
    """Sync: seed and snapshot token state."""

    def test_seed_tokens_sets_state(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = make_oauth_client(raw_client)

        when(time).monotonic().thenReturn(1000.0)
        oauth.seed_tokens("my_access", "my_refresh", 300.0)

        assert oauth.access_token == "my_access"
        assert oauth.refresh_token == "my_refresh"
        assert oauth.is_token_expired is False

    def test_seed_tokens_expired(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = make_oauth_client(raw_client)

        when(time).monotonic().thenReturn(1000.0)
        oauth.seed_tokens("my_access", "my_refresh", expires_in=0)

        assert oauth.is_token_expired is True

    def test_snapshot_tokens_returns_seeded_values(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = make_oauth_client(raw_client)

        when(time).monotonic().thenReturn(1000.0)
        oauth.seed_tokens("my_access", "my_refresh", 300.0)

        access, refresh, expires_at = oauth.snapshot_tokens()
        assert access == "my_access"
        assert refresh == "my_refresh"
        assert expires_at == 1000 + 300

    def test_snapshot_tokens_returns_none_when_empty(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = make_oauth_client(raw_client)

        access, refresh, expires_at = oauth.snapshot_tokens()
        assert access is None
        assert refresh is None
        assert expires_at is None


# ── Async: Seed / Snapshot ──


class TestAsyncOAuthSeedTokens:
    """Async: seed and snapshot token state."""

    @pytest.mark.asyncio()
    async def test_seed_tokens_sets_state(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = make_async_oauth_client(raw_client)

        when(time).monotonic().thenReturn(1000.0)
        oauth.seed_tokens("my_access", "my_refresh", 300.0)

        assert oauth.access_token == "my_access"
        assert oauth.refresh_token == "my_refresh"
        assert oauth.is_token_expired is False

    @pytest.mark.asyncio()
    async def test_seed_tokens_expired(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = make_async_oauth_client(raw_client)

        when(time).monotonic().thenReturn(1000.0)
        oauth.seed_tokens("my_access", "my_refresh", expires_in=0)

        assert oauth.is_token_expired is True

    @pytest.mark.asyncio()
    async def test_snapshot_tokens_returns_seeded_values(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = make_async_oauth_client(raw_client)

        when(time).monotonic().thenReturn(1000.0)
        oauth.seed_tokens("my_access", "my_refresh", 300.0)

        access, refresh, expires_at = oauth.snapshot_tokens()
        assert access == "my_access"
        assert refresh == "my_refresh"
        assert expires_at == 1000 + 300

    @pytest.mark.asyncio()
    async def test_snapshot_tokens_returns_none_when_empty(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = make_async_oauth_client(raw_client)

        access, refresh, expires_at = oauth.snapshot_tokens()
        assert access is None
        assert refresh is None
        assert expires_at is None
