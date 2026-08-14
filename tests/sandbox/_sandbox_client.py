"""Shared mutating-tier ``SmartbrokerClient`` assembly.

Extracts the bearer-load -> seeded-client -> refresh cascade out of
``conftest.py`` so non-pytest callers (the response-capture script) can
reuse the same auth path and attach httpx ``event_hooks`` without
duplicating the flow.
"""

from __future__ import annotations

import os
import time
from functools import partial
from typing import Any, Callable, Mapping, NoReturn, Optional

import httpx

from smartbroker_plus_sdk import FileTokenCache, SmartbrokerClient, TokenResponse
from smartbroker_plus_sdk._auth._environments import (
    Environment,
    resolve as _resolve_endpoints,
)
from smartbroker_plus_sdk import resolve_cache_dir
from smartbroker_plus_sdk.exceptions import SmartbrokerApiError
from tests.sandbox import bootstrap_token as _bootstrap_token
from ._token_source import (
    REFRESH_SKEW_SECONDS,
    SandboxTokenSource,
    load_sandbox_tokens,
    persist_refreshed,
)
from ._two_factor_source import load_sandbox_two_factor_token

_EventHooks = Mapping[str, list[Callable[..., Any]]]

# The sandbox stalls harder than production: modification-properties on a
# freshly placed order has been seen to hold the connection for tens of
# seconds. Sit above the SDK's own default so a slow sandbox answer is
# waited out rather than retried into a ReadTimeout.
SANDBOX_TIMEOUT_SECONDS = 60.0

_BOOTSTRAP_HINT = (
    "Run 'sbplus auth login --env=sand' or "
    "'python tests/sandbox/bootstrap_token.py' to bootstrap."
)


def _raise_runtime_error(hint: str) -> NoReturn:
    """Default ``on_failure`` handler: raise ``RuntimeError`` with ``hint``."""
    raise RuntimeError(hint)


def _load_bearer_with_pkce_fallback(
    base_url: str,
    client_id: str,
    env: Optional[Mapping[str, str]] = None,
) -> SandboxTokenSource:
    """Resolve sandbox bearer tokens; fall back to PKCE on a hard miss.

    The fallback runs the same flow as ``sbplus auth login --env=sand``
    via :func:`tests.sandbox.bootstrap_token._run_from_env` in-process —
    no subprocess. After PKCE writes tokens to the unified cache,
    ``load_sandbox_tokens`` is re-invoked to pick them up.

    The PKCE flow opens a browser and waits for the redirect; the
    developer also approves a push notification on their enrolled
    device when prompted (verbatim: "Approve push notification on
    your enrolled device.").

    Args:
        base_url: Sandbox API base URL.
        client_id: OAuth2 client ID.
        env: Environment mapping forwarded to the loader; defaults
            to ``os.environ``.

    Returns:
        A :class:`SandboxTokenSource` carrying the loaded tokens.

    Raises:
        RuntimeError: When the cascade still has no tokens after the
            PKCE fallback.
    """
    source = load_sandbox_tokens(base_url, client_id, env=env)
    if source is not None:
        return source
    _bootstrap_token._run_from_env()
    source = load_sandbox_tokens(base_url, client_id, env=env)
    if source is None:
        raise RuntimeError(
            f"Sandbox tokens still unavailable after PKCE fallback. {_BOOTSTRAP_HINT}"
        )
    return source


def _build_seeded_client(
    *,
    base_url: str,
    token_url: str,
    client_id: str,
    client_secret: str,
    source: SandboxTokenSource,
    event_hooks: Optional[_EventHooks] = None,
) -> tuple[SmartbrokerClient, httpx.Client]:
    """Build a ``SmartbrokerClient`` seeded from ``source.cached``.

    Args:
        base_url: Sandbox API base URL.
        token_url: OAuth2 token endpoint.
        client_id: OAuth2 client ID.
        client_secret: OAuth2 client secret.
        source: Loaded sandbox token source.
        event_hooks: Optional httpx event-hook mapping threaded into the
            constructed ``httpx.Client``.

    Returns:
        ``(client, httpx_client)``; the caller owns closing the
        ``httpx.Client`` on teardown or on failure.
    """
    httpx_client = httpx.Client(
        base_url=base_url,
        event_hooks=dict(event_hooks) if event_hooks else None,
        timeout=httpx.Timeout(SANDBOX_TIMEOUT_SECONDS),
    )
    client = SmartbrokerClient(
        base_url=base_url,
        token_url=token_url,
        client_id=client_id,
        client_secret=client_secret,
        httpx_client=httpx_client,
    )
    expires_in = max(source.cached.expires_at - time.time(), 0)
    client.set_credentials(
        access_token=source.cached.access_token,
        refresh_token=source.cached.refresh_token,
        expires_in=expires_in,
    )
    client.register_credentials_hook(partial(persist_refreshed, source))
    return client, httpx_client


def refresh_and_persist(
    client: SmartbrokerClient,
    source: SandboxTokenSource,
    *,
    on_failure: Callable[[str], NoReturn],
    httpx_client: Optional[httpx.Client] = None,
) -> TokenResponse:
    """Refresh the access token and write the rotated pair back to the cache.

    The authorization server rotates the refresh token on every refresh
    and invalidates the previous one. Refreshing without persisting
    therefore leaves the shared cache holding a superseded token, and the
    next consumer to present it replays a dead credential — which ends
    the session for everyone using that cache. Every sandbox refresh must
    go through here rather than calling ``refresh_access_token`` directly.

    Args:
        client: The seeded ``SmartbrokerClient``.
        source: The loaded sandbox token source.
        on_failure: Invoked with a hint string when the refresh raises;
            e.g. :func:`pytest.fail` from the pytest fixture.
        httpx_client: The underlying transport; closed before
            ``on_failure`` when supplied.

    Returns:
        The token response from the authorization server.
    """
    try:
        refreshed = client.refresh_access_token()
    except (SmartbrokerApiError, httpx.HTTPError) as exc:
        if httpx_client is not None:
            httpx_client.close()
        on_failure(f"Sandbox token refresh failed: {exc}. {_BOOTSTRAP_HINT}")
    persist_refreshed(
        source,
        access_token=refreshed.access_token,
        refresh_token=refreshed.refresh_token or source.cached.refresh_token,
        expires_in=refreshed.expires_in,
    )
    return refreshed


def _refresh_if_expired(
    client: SmartbrokerClient,
    httpx_client: httpx.Client,
    source: SandboxTokenSource,
    *,
    on_failure: Callable[[str], NoReturn],
) -> None:
    """Refresh the access token when within the safety window.

    Args:
        client: The seeded ``SmartbrokerClient``.
        httpx_client: The underlying transport (closed on failure).
        source: The loaded sandbox token source.
        on_failure: Invoked with a hint string when the refresh raises;
            e.g. :func:`pytest.fail` from the pytest fixture.
    """
    if source.cache is None or not source.cached.is_expired(
        safety_margin=REFRESH_SKEW_SECONDS,
    ):
        return
    refresh_and_persist(
        client,
        source,
        on_failure=on_failure,
        httpx_client=httpx_client,
    )


def build_mutating_client(
    *,
    env: Optional[Mapping[str, str]] = None,
    event_hooks: Optional[_EventHooks] = None,
    on_failure: Optional[Callable[[str], NoReturn]] = None,
) -> tuple[SmartbrokerClient, httpx.Client]:
    """Assemble an authenticated mutating-tier client.

    Composes the bearer load (with in-process PKCE fallback), the seeded
    ``SmartbrokerClient``, and the pre-expiry refresh. 2FA installation
    is left to the caller, which knows its own token source.

    Args:
        env: Environment mapping; defaults to ``os.environ``.
        event_hooks: Optional httpx event-hook mapping threaded into the
            constructed ``httpx.Client`` (e.g. ``{"response": [record_response]}``).
        on_failure: Invoked with a hint string on a hard failure (token
            refresh, etc.). Defaults to raising ``RuntimeError``; the
            pytest fixture passes ``pytest.fail``.

    Returns:
        ``(client, httpx_client)``; the caller owns closing the
        ``httpx.Client``.
    """
    env_map = os.environ if env is None else env
    fail = _raise_runtime_error if on_failure is None else on_failure

    base_url = env_map.get("SB_SANDBOX_BASE_URL", "")
    client_id = env_map.get("SB_SANDBOX_CLIENT_ID", "")
    client_secret = env_map.get("SB_SANDBOX_CLIENT_SECRET", "")

    sandbox_env = Environment(env_map.get("SB_SANDBOX_ENV") or "sand")
    endpoints = _resolve_endpoints(
        sandbox_env,
        override_auth_base=env_map.get("SB_SANDBOX_AUTH_BASE_URL") or None,
    )

    source = _load_bearer_with_pkce_fallback(base_url, client_id, env=env_map)

    client, httpx_client = _build_seeded_client(
        base_url=base_url,
        token_url=endpoints.token_url,
        client_id=client_id,
        client_secret=client_secret,
        source=source,
        event_hooks=event_hooks,
    )
    _refresh_if_expired(client, httpx_client, source, on_failure=fail)

    return client, httpx_client


def install_two_factor_source(
    client: SmartbrokerClient,
    *,
    base_url: str,
    client_id: str,
) -> None:
    """Mint or load the sandbox 2FA token and install it on the client.

    Mutating endpoints such as ``place`` require an ``X-2fa-Token``. Both
    the pytest fixture and the capture script install the same source the
    same way; ``build_mutating_client`` leaves this to the caller because
    the cache key is derived from caller-side config.

    Args:
        client: The mutating-tier ``SmartbrokerClient``.
        base_url: Sandbox API base URL, used to build the cache key.
        client_id: OAuth2 client ID, used to build the cache key.
    """
    cache = FileTokenCache(resolve_cache_dir())
    bearer_token = client.get_valid_access_token()
    token_id = load_sandbox_two_factor_token(
        cache=cache,
        mint_kwargs={
            "client": client.two_factor,
            "bearer_token": bearer_token,
        },
        cache_key=f"{base_url}|{client_id}",
    )
    client.set_two_factor_source(lambda _bearer: token_id)
