"""2FA-guarded HTTP transport primitives.

Wraps an HttpTransport (or AsyncHttpTransport) so that every request
is transparently gated behind a freshly acquired 2FA token. The guard
resolves the bearer token once per call, acquires an approved 2FA token,
then injects both ``Authorization`` and ``X-2FA-TOKEN`` into the outgoing
headers before delegating to the underlying transport.  Pre-setting
``Authorization`` ensures the same bearer token is used for both the 2FA
acquisition step and the actual API request, even when the token source
can rotate between calls.
"""

from collections.abc import Awaitable
from dataclasses import dataclass
from typing import Callable, Optional

from smartbroker_plus_sdk._auth._two_factor_provider import (
    AsyncTwoFactorProvider,
    TwoFactorProvider,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_sdk._transport._response import ModelT, QueryParams

_DEFAULT_POLL_INTERVAL = 2.0
_DEFAULT_TIMEOUT = 300.0
_TWO_FA_TOKEN_HEADER = "X-2FA-TOKEN"
SyncTwoFactorSource = Callable[[str], str]
AsyncTwoFactorSource = Callable[[str], Awaitable[str]]


@dataclass(frozen=True)
class TwoFactorGuardOptions:
    """Tuning knobs for ``TwoFactorGuardedHttpTransport``.

    Bundling the optional knobs into a single value object keeps the
    transport's ``__init__`` signature small (so the guard does not
    accumulate ``noqa: WPS211`` suppressions every time a new optional
    seam is added) and makes the related controls easy to pass around
    as one unit.

    Args:
        poll_interval: Seconds between 2FA status polls when the guard
            mints a token via ``acquire_approved_token``.
        timeout: Maximum seconds to wait for 2FA approval on mint.
        two_factor_source: Optional callback ``(bearer) -> token_id``;
            when supplied, replaces per-request token creation.
    """

    poll_interval: float = _DEFAULT_POLL_INTERVAL
    timeout: float = _DEFAULT_TIMEOUT
    two_factor_source: Optional[SyncTwoFactorSource] = None


@dataclass(frozen=True)
class AsyncTwoFactorGuardOptions:
    """Async counterpart to :class:`TwoFactorGuardOptions`."""

    poll_interval: float = _DEFAULT_POLL_INTERVAL
    timeout: float = _DEFAULT_TIMEOUT
    two_factor_source: Optional[AsyncTwoFactorSource] = None


class TwoFactorGuardedHttpTransport:
    """Sync HTTP transport that gates every mutating request behind 2FA.

    Args:
        http: Underlying transport used to perform the actual HTTP request.
        two_factor: Provider that creates and polls for an approved 2FA token.
        bearer_source: Callable returning the current OAuth2 access token.
        options: Optional tuning knobs (poll interval, timeout, source
            callback). Defaults to ``TwoFactorGuardOptions()``.
    """

    def __init__(
        self,
        http: HttpTransport,
        two_factor: TwoFactorProvider,
        bearer_source: Callable[[], str],
        *,
        options: Optional[TwoFactorGuardOptions] = None,
    ) -> None:
        opts = options or TwoFactorGuardOptions()
        self._http = http
        self._two_factor = two_factor
        self._bearer_source = bearer_source
        self._poll_interval = opts.poll_interval
        self._timeout = opts.timeout
        self._two_factor_source: Optional[SyncTwoFactorSource] = opts.two_factor_source

    def request(  # noqa: WPS211
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        json_body: Optional[object] = None,
        query_params: QueryParams = None,
        headers: Optional[dict[str, str]] = None,
    ) -> ModelT:
        """Send a 2FA-gated request and deserialize the response.

        Args:
            method: HTTP method (GET, POST, etc.).
            path: URL path.
            response_model: Pydantic model to deserialize the response into.
            json_body: Optional JSON-serializable request body.
            query_params: Optional query parameters.
            headers: Extra headers; ``Authorization`` and ``X-2FA-TOKEN`` are always added/overwritten.

        Returns:
            Deserialized response model instance.
        """
        guarded = self._build_guarded_headers(headers)
        return self._http.request(
            method,
            path,
            response_model=response_model,
            json_body=json_body,
            query_params=query_params,
            headers=guarded,
        )

    def request_void(
        self,
        method: str,
        path: str,
        *,
        headers: Optional[dict[str, str]] = None,
    ) -> None:
        """Send a 2FA-gated request that returns no body.

        Args:
            method: HTTP method (DELETE, etc.).
            path: URL path.
            headers: Extra headers; ``Authorization`` and ``X-2FA-TOKEN`` are always added/overwritten.
        """
        guarded = self._build_guarded_headers(headers)
        self._http.request_void(method, path, headers=guarded)

    def _build_guarded_headers(self, extra: Optional[dict[str, str]]) -> dict[str, str]:
        bearer = self._bearer_source()
        if self._two_factor_source is None:
            token_id = self._two_factor.acquire_approved_token(
                bearer, self._poll_interval, self._timeout
            )
        else:
            token_id = self._two_factor_source(bearer)
        built: dict[str, str] = dict(extra or {})
        built["Authorization"] = f"Bearer {bearer}"
        built[_TWO_FA_TOKEN_HEADER] = token_id
        return built


class AsyncTwoFactorGuardedHttpTransport:
    """Async HTTP transport that gates every mutating request behind 2FA.

    Args:
        http: Underlying async transport used to perform the actual HTTP request.
        two_factor: Async provider that creates and polls for an approved 2FA token.
        bearer_source: Async callable returning the current OAuth2 access token.
        options: Optional tuning knobs (poll interval, timeout, source
            callback). Defaults to ``AsyncTwoFactorGuardOptions()``.
    """

    def __init__(
        self,
        http: AsyncHttpTransport,
        two_factor: AsyncTwoFactorProvider,
        bearer_source: Callable[[], Awaitable[str]],
        *,
        options: Optional[AsyncTwoFactorGuardOptions] = None,
    ) -> None:
        opts = options or AsyncTwoFactorGuardOptions()
        self._http = http
        self._two_factor = two_factor
        self._bearer_source = bearer_source
        self._poll_interval = opts.poll_interval
        self._timeout = opts.timeout
        self._two_factor_source: Optional[AsyncTwoFactorSource] = opts.two_factor_source

    async def request(  # noqa: WPS211
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        json_body: Optional[object] = None,
        query_params: QueryParams = None,
        headers: Optional[dict[str, str]] = None,
    ) -> ModelT:
        """Send an async 2FA-gated request and deserialize the response.

        Args:
            method: HTTP method (GET, POST, etc.).
            path: URL path.
            response_model: Pydantic model to deserialize the response into.
            json_body: Optional JSON-serializable request body.
            query_params: Optional query parameters.
            headers: Extra headers; ``Authorization`` and ``X-2FA-TOKEN`` are always added/overwritten.

        Returns:
            Deserialized response model instance.
        """
        built = await self._build_guarded_headers(headers)
        return await self._http.request(
            method,
            path,
            response_model=response_model,
            json_body=json_body,
            query_params=query_params,
            headers=built,
        )

    async def request_void(
        self,
        method: str,
        path: str,
        *,
        headers: Optional[dict[str, str]] = None,
    ) -> None:
        """Send an async 2FA-gated request that returns no body.

        Args:
            method: HTTP method (DELETE, etc.).
            path: URL path.
            headers: Extra headers; ``Authorization`` and ``X-2FA-TOKEN`` are always added/overwritten.
        """
        built = await self._build_guarded_headers(headers)
        await self._http.request_void(method, path, headers=built)

    async def _build_guarded_headers(
        self, extra: Optional[dict[str, str]]
    ) -> dict[str, str]:
        bearer = await self._bearer_source()
        if self._two_factor_source is None:
            token_id = await self._two_factor.acquire_approved_token(
                bearer, self._poll_interval, self._timeout
            )
        else:
            token_id = await self._two_factor_source(bearer)
        built: dict[str, str] = dict(extra or {})
        built["Authorization"] = f"Bearer {bearer}"
        built[_TWO_FA_TOKEN_HEADER] = token_id
        return built
