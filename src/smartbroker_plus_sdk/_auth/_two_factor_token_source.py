# GENERATED FROM _two_factor_token_source_async.py — DO NOT EDIT.
# Run `python tools/unasync.py` to regenerate after editing the source.
"""Cache-first 2FA token source for sync and async SDK consumers."""

import dataclasses
import logging
import time
from typing import Any, Callable, Optional

from typing_extensions import TypedDict, Unpack

from smartbroker_plus_sdk._auth._token_cache._cached_token import (
    CachedToken,
    CachedTwoFactorToken,
)
from smartbroker_plus_sdk._auth._token_cache._token_cache import TokenCache
from smartbroker_plus_sdk._auth._two_factor import TwoFactorClient
from smartbroker_plus_sdk._auth._two_factor_poll import (
    Return,
    Sleep,
    classify_create_result,
    poll_flow,
    validate_poll_args,
)
from smartbroker_plus_sdk._exceptions import (
    AuthenticationError,
    InteractiveApprovalRequired,
    NotFoundError,
    TwoFactorAuthFailedError,
    TwoFactorCause,
    TwoFactorError,
)
from smartbroker_plus_sdk._models._auth import Token, TokenStatus
from smartbroker_plus_sdk._two_factor_migration import warn_two_factor_deprecated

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
    sleep: Callable[[float], Any]  # type: ignore[explicit-any]  # async sleep returns a coroutine, sync sleep returns None; single annotation across twins
    now: Callable[[], float]


def decide_two_factor_action(
    cached: Optional[CachedToken],
    now: float,
    *,
    force_refresh: bool = False,
) -> str:
    """Pure decision: which branch ``get()`` should take.

    Args:
        cached: Bearer entry read from the cache, if any.
        now: Wall-clock seconds used to measure remaining lifetime.
        force_refresh: When ``True``, an approved cached token selects
            refresh regardless of how much lifetime it has left. Absent
            or non-approved cached state is unaffected and still selects
            mint.

    Returns:
        One of ``_USE_CACHED``, ``_REFRESH``, ``_MINT``.
    """
    two_factor = cached.two_factor if cached else None
    if two_factor is None or two_factor.status != TokenStatus.APPROVED.value:
        return _MINT
    if not force_refresh and (two_factor.exp - now) > _SAFETY_MARGIN:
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

    The entry is re-loaded here, immediately before the save, and the 2FA
    token merged onto that fresh read: minting blocks for as long as the
    user takes to approve on their device, and a bearer refresh that lands
    inside that window would be overwritten if the caller's pre-wait
    snapshot were used as the merge base.

    An empty re-read means the session was cleared while the approval was
    pending — a concurrent ``auth logout``, say.  Nothing is written in that
    case: merging onto the caller's snapshot would restore the very access
    token, refresh token and expiry the logout removed.  The approved 2FA
    token is still returned to the caller that requested it; only the
    deleted session stays deleted.

    Args:
        cache: Token cache holding the bearer entry.
        cache_key: Cache key identifying the profile entry.
        cached: Bearer entry the caller read earlier.  Serves the
            no-session guard; it is not the merge base.
        two_factor: Freshly obtained 2FA token to nest on the entry.
    """
    if cached is None:
        return
    current = cache.load(cache_key)
    if current is None:
        return
    cache.save(cache_key, dataclasses.replace(current, two_factor=two_factor))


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
    """Cache-first source for 2FA tokens.

    Deprecated: once the second factor travels with the login flow there
    is no 2FA token to cache and a guarded request consults no source.
    Removed in 1.0; constructing one emits a ``DeprecationWarning`` once
    the migration switch is off.

    Wraps a ``TokenCache`` and 2FA token-service client behind a single
    ``.get()`` entry point.  Returns the cached token when it is ``APPROVED``
    and has more than five minutes of remaining lifetime.  Refreshes via
    ``PATCH`` when within the safety window — the boundary is inclusive, so
    exactly five minutes left already refreshes — and mints fresh when absent
    or ``PENDING``.

    The safety window is internal and not configurable.  A caller that needs
    rotation regardless of remaining lifetime passes ``force_refresh=True`` to
    ``.get()``.  See ``docs/two_factor_tokens.md``.

    Args:
        client: Client for the 2FA token-service.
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
        sleep: Inter-poll wait, called between approval polls. Defaults to the
            standard sleep primitive; inject a fake in tests or a custom waiter
            in a daemon to avoid real blocking.
        now: Wall-clock source feeding the cache branch decision and the poll
            state machine's token-expiry check. Defaults to ``time.time``. The
            approval deadline stays on a real monotonic clock regardless.
    """

    def __init__(
        self,
        client: TwoFactorClient,
        cache: TokenCache,
        cache_key: str,
        **kwargs: Unpack[_TwoFactorSourceOpts],
    ) -> None:
        warn_two_factor_deprecated()
        self._client = client
        self._cache = cache
        self._cache_key = cache_key
        self._poll_interval: float = kwargs.get("poll_interval", _DEFAULT_POLL_INTERVAL)
        self._timeout: float = kwargs.get("timeout", _DEFAULT_TIMEOUT)
        self._pre_approved_token_id: Optional[str] = kwargs.get("pre_approved_token_id")
        self._interactive: bool = kwargs.get("interactive", True)
        self._sleep: Callable[[float], Any] = kwargs.get("sleep", time.sleep)  # type: ignore[explicit-any]
        self._now: Callable[[], float] = kwargs.get("now", time.time)

    def get(
        self,
        bearer_token: str,
        *,
        on_pending: Optional[Callable[[], None]] = None,
        force_refresh: bool = False,
    ) -> str:
        """Return an approved 2FA token ID, using the cache when possible.

        Args:
            bearer_token: OAuth2 access token used for token-service requests.
            on_pending: Optional callback invoked exactly once at the moment a
                device push has been requested — in the mint path, after the
                create-token call succeeds and before the first approval poll.
                Reached for a direct mint and for the refresh-to-mint fallback;
                never when the cached token is served or on a pure refresh.
                Best-effort: an exception it raises is logged and swallowed so
                the approval is not aborted.
            force_refresh: When ``True``, an approved cached token is not
                returned from the cache; the refresh lifecycle runs instead.
                This is an attempt, not a guarantee of a successful ``PATCH``:
                a rejected or unknown token still falls back to a fresh mint,
                with the device approval that implies. Absent or non-approved
                cached state behaves exactly as it does by default.
                Incompatible with ``pre_approved_token_id``. Callers sharing a
                cache key must serialize their forced calls themselves — the
                source adds no lock, and an overlapping ``PATCH`` invalidates
                the token the other call is rotating.

        Returns:
            Approved 2FA token ID.

        Raises:
            TwoFactorAuthFailedError: When the token-service returns 401 on refresh.
            TwoFactorError: On approval timeout or rejection during a fresh mint,
                or — with cause ``INVALID_ARGUMENT``, before any cache or
                token-service call — when ``force_refresh`` is combined with
                ``pre_approved_token_id``.
            InteractiveApprovalRequired: When interactive=False and the mint branch is reached.
        """
        if force_refresh and self._pre_approved_token_id is not None:
            raise TwoFactorError(
                "force_refresh is not supported with pre_approved_token_id",
                cause=TwoFactorCause.INVALID_ARGUMENT,
            )
        if self._pre_approved_token_id is not None:
            return self._pre_approved_token_id
        cached = self._cache.load(self._cache_key)
        decision = decide_two_factor_action(
            cached, self._now(), force_refresh=force_refresh
        )
        if decision == _USE_CACHED:
            assert cached is not None and cached.two_factor is not None
            return cached.two_factor.id
        if decision == _REFRESH:
            assert cached is not None and cached.two_factor is not None
            two_factor = cached.two_factor
            return self._refresh(bearer_token, cached, two_factor, on_pending)
        return self._mint(bearer_token, cached, on_pending)

    def _refresh(
        self,
        bearer_token: str,
        cached: Optional[CachedToken],
        two_factor: CachedTwoFactorToken,
        on_pending: Optional[Callable[[], None]],
    ) -> str:
        try:
            new_token = self._client.refresh_token(two_factor.id, bearer_token)
        except NotFoundError:
            return self._mint(bearer_token, cached, on_pending)
        except AuthenticationError as exc:
            raise TwoFactorAuthFailedError("2FA refresh rejected (401)") from exc
        new_cached = refresh_outcome(new_token)
        if new_cached is None:
            return self._mint(bearer_token, cached, on_pending)
        persist_two_factor_into_cache(self._cache, self._cache_key, cached, new_cached)
        return new_cached.id

    def _notify_pending(self, on_pending: Optional[Callable[[], None]]) -> None:
        """Fire the push-time callback best-effort.

        A flaky notifier must never cost an already-requested approval, so
        ``Exception`` is caught and logged; ``BaseException`` still propagates.
        """
        if on_pending is None:
            return
        try:
            on_pending()
        except Exception:
            _log.warning("on_pending callback raised; continuing 2FA approval")

    def _mint(
        self,
        bearer_token: str,
        cached: Optional[CachedToken],
        on_pending: Optional[Callable[[], None]],
    ) -> str:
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
        self._notify_pending(on_pending)
        gen = poll_flow(token, self._poll_interval, self._timeout, now=self._now)
        action = next(gen)
        while not isinstance(action, Return):
            if isinstance(action, Sleep):
                self._sleep(action.delay)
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
