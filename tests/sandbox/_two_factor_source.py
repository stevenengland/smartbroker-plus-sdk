"""Resolve sandbox-test 2FA tokens from env vars or the unified CLI cache.

Mirrors :mod:`tests.sandbox._token_source` for 2FA: env var first
(``SB_SANDBOX_TWO_FACTOR_TOKEN_ID``), then the nested ``two_factor`` field
on the bearer entry in :class:`FileTokenCache`, then a refresh-before-expiry
``PATCH`` against ``/token-service/api/v1/{id}``, else a fresh mint via
``POST /token-service/api/v1/`` followed by status polling.
"""

from __future__ import annotations

import dataclasses
import os
import sys
import time
from dataclasses import dataclass
from typing import Any, Mapping, Optional

from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedTwoFactorToken
from smartbroker_plus_sdk._auth._two_factor import TwoFactorClient
from smartbroker_plus_sdk._auth._two_factor_token_source import token_to_cached
from smartbroker_plus_sdk._models._auth import TokenStatus

_SAFETY_MARGIN = 300.0
_ENV_TWO_FACTOR_TOKEN_ID = "SB_SANDBOX_TWO_FACTOR_TOKEN_ID"
_ENV_TWO_FACTOR_TTL_SECONDS = 1800.0

_USE_CACHED = "use_cached"
_REFRESH = "refresh"
_MINT = "mint"


@dataclass(frozen=True)
class SandboxTwoFactorSource:
    """Loaded sandbox 2FA token plus the cache backing it, if any.

    Attributes:
        cached: The 2FA token snapshot seeded into the client.
        cache: The ``FileTokenCache`` the token was read from, or
            ``None`` when sourced from environment variables.
        cache_key: The bearer cache key used to read/write the nested
            2FA entry; ``None`` for the env path.
    """

    cached: CachedTwoFactorToken
    cache: Optional[FileTokenCache]
    cache_key: Optional[str] = None


def _decide_action(cached: Optional[CachedTwoFactorToken], now: float) -> str:
    """Pure decision: which branch the cascade should take.

    Args:
        cached: The 2FA token snapshot read from cache, or ``None``.
        now: Wall-clock timestamp in epoch seconds.

    Returns:
        One of ``_USE_CACHED``, ``_REFRESH``, ``_MINT``.
    """
    if cached is None or cached.status != TokenStatus.APPROVED.value:
        return _MINT
    if (cached.exp - now) > _SAFETY_MARGIN:
        return _USE_CACHED
    return _REFRESH


@dataclass(frozen=True)
class _CacheBinding:
    """Cache + bearer key bundled for single-arg lookup helpers."""

    cache: FileTokenCache
    cache_key: str


def _read_two_factor_from_cache(
    binding: _CacheBinding,
) -> Optional[CachedTwoFactorToken]:
    """Return the nested ``two_factor`` field from the bearer entry.

    Args:
        binding: Cache + bearer cache key.

    Returns:
        The cached 2FA snapshot, or ``None`` if the bearer entry is
        missing, carries no nested 2FA token, or ``cache_key`` is empty.
    """
    if not binding.cache_key:
        return None
    bearer = binding.cache.load(binding.cache_key)
    if bearer is None:
        return None
    return bearer.two_factor


def _mint_two_factor(
    cache: FileTokenCache,
    mint_kwargs: Mapping[str, Any],
    interactive: bool,
) -> CachedTwoFactorToken:
    """Mint a fresh 2FA token via ``TwoFactorClient.create_token``.

    Minting polls the token-service until a human approves the push
    notification on their enrolled device, so it is only attempted when
    a terminal is attached. A non-interactive run (CI, ``--short``, any
    piped stdio) fast-fails instead of blocking on an approval that can
    never arrive — pre-provision ``SB_SANDBOX_TWO_FACTOR_TOKEN_ID``
    there.

    Args:
        cache: File-backed cache (used by callers to persist on success).
        mint_kwargs: ``{"client": TwoFactorClient, "bearer_token": str}``.
        interactive: Whether a terminal is attached to drive the push
            approval. When ``False`` the mint is refused outright.

    Returns:
        A ``CachedTwoFactorToken`` snapshot from the freshly minted token.

    Raises:
        RuntimeError: When ``interactive`` is ``False`` — minting needs a
            human to approve the push notification.
    """
    if not interactive:
        raise RuntimeError(
            "2FA token mint requires an interactive terminal (stderr is "
            "not a TTY). For non-interactive runs (CI, --short), set "
            "SB_SANDBOX_TWO_FACTOR_TOKEN_ID to a pre-approved token id."
        )
    client: TwoFactorClient = mint_kwargs["client"]
    bearer_token: str = mint_kwargs["bearer_token"]
    print(
        "[sandbox 2FA] Approve the push notification on your enrolled "
        "device (waiting up to 300s)...",
        file=sys.stderr,
        flush=True,
    )
    token_id = client.acquire_approved_token(bearer_token)
    fetched = client.get_token(token_id, bearer_token)
    if fetched is None:
        return CachedTwoFactorToken(
            id=token_id,
            status=TokenStatus.APPROVED.value,
            iat=int(time.time()),
            exp=int(time.time() + _ENV_TWO_FACTOR_TTL_SECONDS),
        )
    return token_to_cached(fetched, status_override=TokenStatus.APPROVED.value)


def _refresh_two_factor(
    cache: FileTokenCache,
    cached: CachedTwoFactorToken,
    mint_kwargs: Mapping[str, Any],
) -> CachedTwoFactorToken:
    """Refresh ``cached`` via ``TwoFactorClient.refresh_token``.

    Args:
        cache: File-backed cache (used by callers to persist on success).
        cached: The 2FA snapshot that is within the safety window.
        mint_kwargs: ``{"client": TwoFactorClient, "bearer_token": str}``.

    Returns:
        A refreshed ``CachedTwoFactorToken`` snapshot.
    """
    client: TwoFactorClient = mint_kwargs["client"]
    bearer_token: str = mint_kwargs["bearer_token"]
    new_token = client.refresh_token(cached.id, bearer_token)
    return token_to_cached(new_token, status_override=TokenStatus.APPROVED.value)


def load_sandbox_two_factor_token(
    cache: FileTokenCache,
    mint_kwargs: Mapping[str, Any],
    env: Optional[Mapping[str, str]] = None,
    cache_key: str = "",
    now: Optional[float] = None,
    interactive: Optional[bool] = None,
) -> SandboxTwoFactorSource:
    """Resolve a sandbox 2FA token via env var, then file cache, then mint.

    The terminal mint branch needs a human to approve a push
    notification, so it is only reached when ``interactive`` resolves
    truthy. A non-interactive run (CI, ``--short``, piped stdio) that
    falls through to mint raises ``RuntimeError`` instead of hanging —
    pre-provision ``SB_SANDBOX_TWO_FACTOR_TOKEN_ID`` there.

    Args:
        cache: File-backed bearer cache; the 2FA token is nested under
            ``cache_key``.
        mint_kwargs: Forwarded to ``_mint_two_factor`` /
            ``_refresh_two_factor``. Must carry ``client`` and
            ``bearer_token``.
        env: Environment mapping to consult; defaults to ``os.environ``.
        cache_key: Bearer cache key (``base_url|client_id``). When
            empty, the cache path is skipped and the cascade goes
            straight to mint.
        now: Wall-clock timestamp override (epoch seconds); defaults to
            ``time.time()``.
        interactive: Whether a terminal is attached to drive a push
            approval; defaults to ``sys.stderr.isatty()``. Only consulted
            on the mint branch — the env-var and cache branches resolve
            non-interactively.

    Returns:
        A ``SandboxTwoFactorSource`` with the active token snapshot.

    Raises:
        RuntimeError: When the cascade falls through to mint but no
            terminal is attached.
    """
    is_interactive = sys.stderr.isatty() if interactive is None else interactive
    env_map = os.environ if env is None else env
    token_id = env_map.get(_ENV_TWO_FACTOR_TOKEN_ID, "")
    if token_id:
        env_cached = CachedTwoFactorToken(
            id=token_id,
            status=TokenStatus.APPROVED.value,
            iat=int(time.time()),
            exp=int(time.time() + _ENV_TWO_FACTOR_TTL_SECONDS),
        )
        return SandboxTwoFactorSource(cached=env_cached, cache=None, cache_key=None)

    cached = _read_two_factor_from_cache(_CacheBinding(cache, cache_key))
    decision = _decide_action(cached, time.time() if now is None else now)
    if decision == _USE_CACHED:
        assert cached is not None
        return SandboxTwoFactorSource(cached=cached, cache=cache, cache_key=cache_key)
    if decision == _REFRESH:
        assert cached is not None
        refreshed = _refresh_two_factor(cache, cached, mint_kwargs)
        _persist_refreshed_two_factor(cache, cache_key, refreshed)
        return SandboxTwoFactorSource(
            cached=refreshed, cache=cache, cache_key=cache_key
        )
    minted = _mint_two_factor(cache, mint_kwargs, is_interactive)
    _persist_refreshed_two_factor(cache, cache_key, minted)
    return SandboxTwoFactorSource(cached=minted, cache=cache, cache_key=cache_key)


def _persist_refreshed_two_factor(
    cache: FileTokenCache,
    cache_key: str,
    refreshed: CachedTwoFactorToken,
) -> None:
    """Write ``refreshed`` back onto the bearer entry under ``cache_key``.

    No-op when ``cache_key`` is empty or when the bearer entry is
    missing — a 2FA token outlives no session.

    Args:
        cache: File-backed cache holding the bearer entry.
        cache_key: Bearer cache key.
        refreshed: The new 2FA snapshot to persist.
    """
    if not cache_key:
        return
    bearer = cache.load(cache_key)
    if bearer is None:
        return
    cache.save(cache_key, dataclasses.replace(bearer, two_factor=refreshed))
