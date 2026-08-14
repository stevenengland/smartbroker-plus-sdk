from __future__ import annotations

import time
from pathlib import Path
from typing import NoReturn

import httpx
from mockito import mock, unstub, when

from smartbroker_plus_sdk import (
    CachedToken,
    FileTokenCache,
    SmartbrokerClient,
    TokenResponse,
)
from tests.sandbox import _sandbox_client
from tests.sandbox._token_source import (  # private-import-allow: test-suite-internal helper
    SandboxTokenSource,
)


def _unexpected_failure(hint: str) -> NoReturn:
    raise AssertionError(f"unexpected failure: {hint}")


def test_event_hooks_threaded_into_httpx_client() -> None:
    # given
    def hook(_resp: httpx.Response) -> None: ...

    env = {
        "SB_SANDBOX_BASE_URL": "https://api.sand.example.com",
        "SB_SANDBOX_CLIENT_ID": "cid",
        "SB_SANDBOX_CLIENT_SECRET": "secret",
    }
    source = SandboxTokenSource(
        cached=CachedToken(
            access_token="access",
            refresh_token="refresh",
            expires_at=time.time() + 3600.0,
        ),
        cache=None,
        cache_key=None,
    )
    when(_sandbox_client)._load_bearer_with_pkce_fallback(
        "https://api.sand.example.com", "cid", env=env
    ).thenReturn(source)

    # when
    _client, httpx_client = _sandbox_client.build_mutating_client(
        env=env, event_hooks={"response": [hook]}
    )

    # then
    try:
        assert hook in httpx_client.event_hooks["response"]
    finally:
        httpx_client.close()
        unstub()


def test_refresh_writes_the_rotated_pair_back_to_the_cache(tmp_path: Path) -> None:
    # given
    cache = FileTokenCache(tmp_path)
    cache_key = "https://api.sand.example.com|cid"
    cache.save(
        cache_key,
        CachedToken(
            access_token="old-access",
            refresh_token="old-refresh",
            expires_at=time.time() + 3600.0,
        ),
    )
    loaded = cache.load(cache_key)
    assert loaded is not None
    source = SandboxTokenSource(cached=loaded, cache=cache, cache_key=cache_key)

    client = mock(SmartbrokerClient)
    when(client).refresh_access_token().thenReturn(
        TokenResponse(
            access_token="new-access",
            refresh_token="new-refresh",
            expires_in=300,
            token_type="Bearer",
        )
    )

    # when
    try:
        _sandbox_client.refresh_and_persist(
            client, source, on_failure=_unexpected_failure
        )
    finally:
        unstub()

    # then
    stored = cache.load(cache_key)
    assert stored is not None
    assert stored.refresh_token == "new-refresh"
    assert stored.access_token == "new-access"


def test_seeded_client_persists_a_rotation_it_performs_implicitly(
    tmp_path: Path,
) -> None:
    # given a client seeded from the shared cache, holding a spent bearer
    cache = FileTokenCache(tmp_path)
    cache_key = "https://api.sand.example.com|cid"
    cache.save(
        cache_key,
        CachedToken(
            access_token="spent-access",
            refresh_token="spent-refresh",
            expires_at=time.time() - 1,
        ),
    )
    loaded = cache.load(cache_key)
    assert loaded is not None
    source = SandboxTokenSource(cached=loaded, cache=cache, cache_key=cache_key)
    client, httpx_client = _sandbox_client._build_seeded_client(
        base_url="https://api.sand.example.com",
        token_url="https://auth.sand.example.com/token",
        client_id="cid",
        client_secret="secret",
        source=source,
    )
    when(httpx_client).post(...).thenReturn(
        httpx.Response(
            200,
            json={
                "access_token": "rotated-access",
                "refresh_token": "rotated-refresh",
                "expires_in": 300,
                "token_type": "Bearer",
            },
        )
    )

    # when a tier outlives the bearer and the client refreshes on its own
    try:
        client.get_valid_access_token()
    finally:
        httpx_client.close()
        unstub()

    # then the shared cache holds the live refresh token, not the spent one
    stored = FileTokenCache(tmp_path).load(cache_key)
    assert stored is not None
    assert stored.access_token == "rotated-access"
    assert stored.refresh_token == "rotated-refresh"
