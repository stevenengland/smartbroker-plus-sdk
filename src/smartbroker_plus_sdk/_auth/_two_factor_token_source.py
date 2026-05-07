"""Cache-first 2FA token source for sync and async SDK consumers."""

import asyncio
import dataclasses
import time
from typing import Optional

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
    NotFoundError,
    TwoFactorAuthFailedError,
    TwoFactorError,
)
from smartbroker_plus_sdk._models._auth import ApprovalRequiredError, TokenStatus

_SAFETY_MARGIN = 300.0
_DEFAULT_POLL_INTERVAL = 2.0
_DEFAULT_TIMEOUT = 300.0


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
    """

    def __init__(
        self,
        client: TwoFactorClient,
        cache: TokenCache,
        cache_key: str,
        *,
        poll_interval: float = _DEFAULT_POLL_INTERVAL,
        timeout: float = _DEFAULT_TIMEOUT,
    ) -> None:
        self._client = client
        self._cache = cache
        self._cache_key = cache_key
        self._poll_interval = poll_interval
        self._timeout = timeout

    def get(self, bearer_token: str) -> str:
        """Return an approved 2FA token ID, using the cache when possible.

        Args:
            bearer_token: OAuth2 access token used for token-service requests.

        Returns:
            Approved 2FA token ID.

        Raises:
            TwoFactorAuthFailedError: When the token-service returns 401 on refresh.
            TwoFactorError: On approval timeout or rejection during a fresh mint.
        """
        cached = self._cache.load(self._cache_key)
        two_factor = cached.two_factor if cached else None

        if two_factor is not None and two_factor.status == TokenStatus.APPROVED.value:
            remaining = two_factor.exp - time.time()
            if remaining > _SAFETY_MARGIN:
                return two_factor.id
            return self._refresh(bearer_token, cached, two_factor)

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
        new_id = new_token.id
        if new_id is None:
            return self._mint(bearer_token, cached)
        self._persist(
            cached,
            CachedTwoFactorToken(
                id=new_id,
                status=(
                    new_token.status.value
                    if new_token.status
                    else TokenStatus.APPROVED.value
                ),
                iat=new_token.iat,
                exp=new_token.exp,
            ),
        )
        return new_id

    def _mint(self, bearer_token: str, cached: Optional[CachedToken]) -> str:
        validate_poll_args(self._poll_interval, self._timeout)
        create_result = self._client.create_token(bearer_token)
        if isinstance(create_result, ApprovalRequiredError):
            raise TwoFactorError("Device-bound token requires approval")
        token = create_result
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
            self._persist(
                cached,
                CachedTwoFactorToken(
                    id=action.token_id,
                    status=TokenStatus.APPROVED.value,
                    iat=token.iat,
                    exp=token.exp,
                ),
            )
        return action.token_id

    def _persist(
        self,
        cached: Optional[CachedToken],
        updated_two_factor: CachedTwoFactorToken,
    ) -> None:
        if cached is None:
            return
        self._cache.save(
            self._cache_key,
            dataclasses.replace(cached, two_factor=updated_two_factor),
        )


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
    """

    def __init__(
        self,
        client: AsyncTwoFactorClient,
        cache: TokenCache,
        cache_key: str,
        *,
        poll_interval: float = _DEFAULT_POLL_INTERVAL,
        timeout: float = _DEFAULT_TIMEOUT,
    ) -> None:
        self._client = client
        self._cache = cache
        self._cache_key = cache_key
        self._poll_interval = poll_interval
        self._timeout = timeout

    async def get(self, bearer_token: str) -> str:
        """Return an approved 2FA token ID, using the cache when possible.

        Args:
            bearer_token: OAuth2 access token used for token-service requests.

        Returns:
            Approved 2FA token ID.

        Raises:
            TwoFactorAuthFailedError: When the token-service returns 401 on refresh.
            TwoFactorError: On approval timeout or rejection during a fresh mint.
        """
        cached = self._cache.load(self._cache_key)
        two_factor = cached.two_factor if cached else None

        if two_factor is not None and two_factor.status == TokenStatus.APPROVED.value:
            remaining = two_factor.exp - time.time()
            if remaining > _SAFETY_MARGIN:
                return two_factor.id
            return await self._refresh(bearer_token, cached, two_factor)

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
        new_id = new_token.id
        if new_id is None:
            return await self._mint(bearer_token, cached)
        self._persist(
            cached,
            CachedTwoFactorToken(
                id=new_id,
                status=(
                    new_token.status.value
                    if new_token.status
                    else TokenStatus.APPROVED.value
                ),
                iat=new_token.iat,
                exp=new_token.exp,
            ),
        )
        return new_id

    async def _mint(self, bearer_token: str, cached: Optional[CachedToken]) -> str:
        validate_poll_args(self._poll_interval, self._timeout)
        create_result = await self._client.create_token(bearer_token)
        if isinstance(create_result, ApprovalRequiredError):
            raise TwoFactorError("Device-bound token requires approval")
        token = create_result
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
            self._persist(
                cached,
                CachedTwoFactorToken(
                    id=action.token_id,
                    status=TokenStatus.APPROVED.value,
                    iat=token.iat,
                    exp=token.exp,
                ),
            )
        return action.token_id

    def _persist(
        self,
        cached: Optional[CachedToken],
        updated_two_factor: CachedTwoFactorToken,
    ) -> None:
        if cached is None:
            return
        self._cache.save(
            self._cache_key,
            dataclasses.replace(cached, two_factor=updated_two_factor),
        )
