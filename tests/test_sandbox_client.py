from __future__ import annotations

import time

import httpx
from mockito import unstub, when

from smartbroker_plus_sdk import CachedToken
from tests.sandbox import _sandbox_client
from tests.sandbox._token_source import (  # private-import-allow: test-suite-internal helper
    SandboxTokenSource,
)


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
