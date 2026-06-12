"""Cache-first 2FA token source for sync and async SDK consumers."""

import asyncio
import dataclasses
import logging
import time
from typing import Optional

from typing_extensions import TypedDict, Unpack

from smartbroker_plus_sdk._auth._token_cache._cached_token import (
    CachedToken,
    CachedTwoFactorToken,
)
from smartbroker_plus_sdk._auth._token_cache._token_cache import TokenCache
from smartbroker_plus_sdk._auth._two_factor import AsyncTwoFactorClient, TwoFactorClient
from smartbroker_plus_sdk._auth._two_factor_poll import (
    Return,
    Sleep,
    poll_flow,
    validate_poll_args,
)
from smartbroker_plus_sdk._exceptions import (
    AuthenticationError,
    InteractiveApprovalRequired,
    NotFoundError,
    TwoFactorAuthFailedError,
    TwoFactorError,
)
from smartbroker_plus_sdk._models._auth import ApprovalRequiredError, Token, TokenStatus

_log = logging.getLogger(__name__)
_SAFETY_MARGIN = 300.0
_DEFAULT_POLL_INTERVAL = 2.0
_DEFAULT_TIMEOUT = 300.0

_USE_CACHED = "use_cached"
_REFRESH = "refresh"
_MINT = "mint"


class _TwoFactorSourceOpts(TypedDict, total=False):
    poll_interval: float
    timeout: float
    pre_approved_token_id: Optional[str]
    interactive: bool


def _decide_two_factor_action(cached: Optional[CachedToken], now: float) -> str:
    """Pure decision: which branch ``get()`` should take.

    Returns one of ``_USE_CACHED``, ``_REFRESH``, ``_MINT``.
    """
    two_factor = cached.two_factor if cached else None
    if two_factor is None or two_factor.status != TokenStatus.APPROVED.value:
        return _MINT
    if (two_factor.exp - now) > _SAFETY_MARGIN:
        return _USE_CACHED
    return _REFRESH


def token_to_cached(
    token: Token,
    *,
    status_override: Optional[str] = None,
) -> CachedTwoFactorToken:
    """Build a ``CachedTwoFactorToken`` from a service ``Token``.

    Args:
        token: Token returned by the 2FA service.
        status_override: Force a specific status string (e.g. when the
            caller has just observed an APPROVED transition). When
            ``None`` the token's own status is used, defaulting to
            ``APPROVED`` if absent.

    Returns:
        A frozen value object suitable for nesting on ``CachedToken``.
    """
    if status_override is None:
        status = token.status.value if token.status else TokenStatus.APPROVED.value
    else:
        status = status_override
    token_id = "" if token.id is None else str(token.id)
    return CachedTwoFactorToken(
        id=token_id,
        status=status,
        iat=token.iat,
        exp=token.exp,
    )


def evict_two_factor_from_cache(
    cache: TokenCache,
    cache_key: str,
    bearer: CachedToken,
) -> None:
    """Clear the nested 2FA token from the bearer entry under ``cache_key``.

    Args:
        cache: Token cache holding the bearer entry.
        cache_key: Cache key identifying the profile entry.
        bearer: Current cached bearer token to evict from.
    """
    cache.save(cache_key, dataclasses.replace(bearer, two_factor=None))


def persist_two_factor_into_cache(
    cache: TokenCache,
    cache_key: str,
    cached: Optional[CachedToken],
    two_factor: CachedTwoFactorToken,
) -> None:
    """Save ``two_factor`` nested on the bearer entry under ``cache_key``.

    Does nothing when there is no cached bearer to attach to — the 2FA
    token is meaningless without an associated session.
    """
    if cached is None:
        return
    cache.save(cache_key, dataclasses.replace(cached, two_factor=two_factor))


def classify_create_result(create_result: "ApprovalRequiredError | Token") -> Token:
    """Pure decision: interpret the create-token result.

    Args:
        create_result: Value returned by ``create_token`` — either a ready
            ``Token`` or an ``ApprovalRequiredError`` for a device-bound
            token that still needs out-of-band approval.

    Returns:
        The ready ``Token`` when no approval is required.

    Raises:
        TwoFactorError: When the result signals that device-bound approval
            is required.
    """
    if isinstance(create_result, ApprovalRequiredError):
        raise TwoFactorError("Device-bound token requires approval")
    return create_result


def refresh_outcome(new_token: Token) -> Optional[CachedTwoFactorToken]:
    """Pure decision: classify a refreshed token into a cache entry.

    Args:
        new_token: Token returned by the refresh call.

    Returns:
        The ``CachedTwoFactorToken`` to persist when the refreshed token
        carries an id, or ``None`` to signal the mint fallback.
    """
    new_cached = token_to_cached(new_token)
    if not new_cached.id:
        return None
    return new_cached


class TwoFactorTokenSource:
    """Cache-first sync source for 2FA tokens.

    Wraps a ``TokenCache`` and ``TwoFactorClient`` behind a single ``.get()``
    entry point.  Returns the cached token when it is ``APPROVED`` and has
    more than five minutes of remaining lifetime.  Refreshes via ``PATCH``
    when within the safety window; mints fresh when absent or ``PENDING``.

    Args:
        client: Sync client for the 2FA token-service.
        cache: Token cache holding the ``CachedToken`` for this profile.
        cache_key: Cache key identifying the profile entry.
        poll_interval: Seconds between approval polls on a fresh mint.
        timeout: Maximum seconds to wait for mint approval.
        pre_approved_token_id: When set, ``get()`` returns this ID immediately
            without touching the cache or token-service.  Use in test
            environments where a token is pre-approved out-of-band.
        interactive: When ``False``, raises ``InteractiveApprovalRequired``
            instead of blocking for user approval during a fresh mint.
            Defaults to ``True``; set to ``False`` in headless / CI contexts.
    """

    def __init__(
        self,
        client: TwoFactorClient,
        cache: TokenCache,
        cache_key: str,
        **kwargs: Unpack[_TwoFactorSourceOpts],
    ) -> None:
        self._client = client
        self._cache = cache
        self._cache_key = cache_key
        self._poll_interval: float = kwargs.get("poll_interval", _DEFAULT_POLL_INTERVAL)
        self._timeout: float = kwargs.get("timeout", _DEFAULT_TIMEOUT)
        self._pre_approved_token_id: Optional[str] = kwargs.get("pre_approved_token_id")
        self._interactive: bool = kwargs.get("interactive", True)

    def get(self, bearer_token: str) -> str:
        """Return an approved 2FA token ID, using the cache when possible.

        Args:
            bearer_token: OAuth2 access token used for token-service requests.

        Returns:
            Approved 2FA token ID.

        Raises:
            TwoFactorAuthFailedError: When the token-service returns 401 on refresh.
            TwoFactorError: On approval timeout or rejection during a fresh mint.
            InteractiveApprovalRequired: When interactive=False and the mint branch is reached.
        """
        if self._pre_approved_token_id is not None:
            return self._pre_approved_token_id
        cached = self._cache.load(self._cache_key)
        decision = _decide_two_factor_action(cached, time.time())
        if decision == _USE_CACHED:
            assert cached is not None and cached.two_factor is not None
            return cached.two_factor.id
        if decision == _REFRESH:
            assert cached is not None and cached.two_factor is not None
            return self._refresh(bearer_token, cached, cached.two_factor)
        return self._mint(bearer_token, cached)

    def _refresh(
        self,
        bearer_token: str,
        cached: Optional[CachedToken],
        two_factor: CachedTwoFactorToken,
    ) -> str:
        try:
            new_token = self._client.refresh_token(two_factor.id, bearer_token)
        except NotFoundError:
            return self._mint(bearer_token, cached)
        except AuthenticationError as exc:
            raise TwoFactorAuthFailedError("2FA refresh rejected (401)") from exc
        new_cached = refresh_outcome(new_token)
        if new_cached is None:
            return self._mint(bearer_token, cached)
        persist_two_factor_into_cache(self._cache, self._cache_key, cached, new_cached)
        return new_cached.id

    def _mint(self, bearer_token: str, cached: Optional[CachedToken]) -> str:
        if not self._interactive:
            _log.warning(
                "2FA mint required but interactive=False; raising InteractiveApprovalRequired"
            )
            raise InteractiveApprovalRequired("2FA mint requires interactive approval")
        _log.info(
            "waiting for 2FA approval on enrolled device (timeout %.0fs)",
            self._timeout,
        )
        validate_poll_args(self._poll_interval, self._timeout)
        token = classify_create_result(self._client.create_token(bearer_token))
        gen = poll_flow(token, self._poll_interval, self._timeout)
        action = next(gen)
        while not isinstance(action, Return):
            if isinstance(action, Sleep):
                time.sleep(action.delay)
                action = gen.send(None)
            else:
                action = gen.send(
                    self._client.get_token_status(action.token_id, bearer_token)
                )
        if token.id is not None:
            persist_two_factor_into_cache(
                self._cache,
                self._cache_key,
                cached,
                token_to_cached(token, status_override=TokenStatus.APPROVED.value),
            )
        return action.token_id


class AsyncTwoFactorTokenSource:
    """Cache-first async source for 2FA tokens.

    Async counterpart of ``TwoFactorTokenSource``.  All behaviour is
    identical; I/O is delegated to ``AsyncTwoFactorClient``.

    Args:
        client: Async client for the 2FA token-service.
        cache: Token cache holding the ``CachedToken`` for this profile.
        cache_key: Cache key identifying the profile entry.
        poll_interval: Seconds between approval polls on a fresh mint.
        timeout: Maximum seconds to wait for mint approval.
        pre_approved_token_id: When set, ``get()`` returns this ID immediately
            without touching the cache or token-service.  Use in test
            environments where a token is pre-approved out-of-band.
        interactive: When ``False``, raises ``InteractiveApprovalRequired``
            instead of blocking for user approval during a fresh mint.
            Defaults to ``True``; set to ``False`` in headless / CI contexts.
    """

    def __init__(
        self,
        client: AsyncTwoFactorClient,
        cache: TokenCache,
        cache_key: str,
        **kwargs: Unpack[_TwoFactorSourceOpts],
    ) -> None:
        self._client = client
        self._cache = cache
        self._cache_key = cache_key
        self._poll_interval: float = kwargs.get("poll_interval", _DEFAULT_POLL_INTERVAL)
        self._timeout: float = kwargs.get("timeout", _DEFAULT_TIMEOUT)
        self._pre_approved_token_id: Optional[str] = kwargs.get("pre_approved_token_id")
        self._interactive: bool = kwargs.get("interactive", True)

    async def get(self, bearer_token: str) -> str:
        """Return an approved 2FA token ID, using the cache when possible.

        Args:
            bearer_token: OAuth2 access token used for token-service requests.

        Returns:
            Approved 2FA token ID.

        Raises:
            TwoFactorAuthFailedError: When the token-service returns 401 on refresh.
            TwoFactorError: On approval timeout or rejection during a fresh mint.
            InteractiveApprovalRequired: When interactive=False and the mint branch is reached.
        """
        if self._pre_approved_token_id is not None:
            return self._pre_approved_token_id
        cached = self._cache.load(self._cache_key)
        decision = _decide_two_factor_action(cached, time.time())
        if decision == _USE_CACHED:
            assert cached is not None and cached.two_factor is not None
            return cached.two_factor.id
        if decision == _REFRESH:
            assert cached is not None and cached.two_factor is not None
            return await self._refresh(bearer_token, cached, cached.two_factor)
        return await self._mint(bearer_token, cached)

    async def _refresh(
        self,
        bearer_token: str,
        cached: Optional[CachedToken],
        two_factor: CachedTwoFactorToken,
    ) -> str:
        try:
            new_token = await self._client.refresh_token(two_factor.id, bearer_token)
        except NotFoundError:
            return await self._mint(bearer_token, cached)
        except AuthenticationError as exc:
            raise TwoFactorAuthFailedError("2FA refresh rejected (401)") from exc
        new_cached = refresh_outcome(new_token)
        if new_cached is None:
            return await self._mint(bearer_token, cached)
        persist_two_factor_into_cache(self._cache, self._cache_key, cached, new_cached)
        return new_cached.id

    async def _mint(self, bearer_token: str, cached: Optional[CachedToken]) -> str:
        if not self._interactive:
            _log.warning(
                "2FA mint required but interactive=False; raising InteractiveApprovalRequired"
            )
            raise InteractiveApprovalRequired("2FA mint requires interactive approval")
        _log.info(
            "waiting for 2FA approval on enrolled device (timeout %.0fs)",
            self._timeout,
        )
        validate_poll_args(self._poll_interval, self._timeout)
        token = classify_create_result(await self._client.create_token(bearer_token))
        gen = poll_flow(token, self._poll_interval, self._timeout)
        action = next(gen)
        while not isinstance(action, Return):
            if isinstance(action, Sleep):
                await asyncio.sleep(action.delay)
                action = gen.send(None)
            else:
                action = gen.send(
                    await self._client.get_token_status(action.token_id, bearer_token)
                )
        if token.id is not None:
            persist_two_factor_into_cache(
                self._cache,
                self._cache_key,
                cached,
                token_to_cached(token, status_override=TokenStatus.APPROVED.value),
            )
        return action.token_id
