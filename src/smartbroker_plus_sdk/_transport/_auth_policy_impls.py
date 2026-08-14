# GENERATED FROM _auth_policy_impls_async.py — DO NOT EDIT.
# Run `python tools/unasync.py` to regenerate after editing the source.
"""Concrete authentication policy implementations for HTTP transport."""

import inspect
from collections.abc import MutableMapping
from typing import Callable, Union

BearerTokenSource = Union[str, Callable[[], object]]

_AUTH_HEADER = "Authorization"
_AUTH_HEADER_LOWER = _AUTH_HEADER.lower()


def _carries_authorization(headers: MutableMapping[str, str]) -> bool:
    """Report whether the mapping already holds an Authorization header.

    Header names are case-insensitive on the wire, so a caller spelling
    the header ``authorization`` owns the credential just as much as one
    spelling it ``Authorization``. Matching only the canonical spelling
    would add a second entry and put two Authorization headers on the
    request.

    Args:
        headers: Header mapping to inspect.

    Returns:
        True when any key matches Authorization irrespective of case.
    """
    return any(name.lower() == _AUTH_HEADER_LOWER for name in headers)


def _resolve_token(source: BearerTokenSource) -> object:
    """Resolve a bearer token from a string or callable, awaiting if needed.

    Args:
        source: A raw token string or a callable returning a token (which
            may itself be awaitable).

    Returns:
        The resolved token, ready to render into the Authorization header.
    """
    if callable(source):
        called = source()
        if inspect.isawaitable(called):
            return called
        return called
    return source


def _apply_bearer(
    headers: MutableMapping[str, str],
    source: BearerTokenSource,
) -> None:
    """Set the Authorization header unless the caller already set one.

    Leaving a pre-set header alone is what keeps a two-factor-guarded
    request coherent. The guard resolves a bearer, mints an
    ``X-2FA-TOKEN`` against that exact bearer, and passes both down as
    request headers; the approval wait in between is long enough for the
    token source to rotate. Re-resolving here would ship an
    ``Authorization`` naming a bearer the two-factor token was never
    minted against, which the vendor rejects with a 401.

    Args:
        headers: Mutable header mapping to inject the bearer into.
        source: A raw token string or a callable returning a token.
    """
    if not _carries_authorization(headers):
        token = _resolve_token(source)
        headers[_AUTH_HEADER] = f"Bearer {token}"


class ApiKeyBearerPolicy:
    """Adds Authorization (Bearer) and optionally X-API-KEY headers.

    Used for the main B2B API. When ``api_key`` is ``None`` the
    ``X-API-KEY`` header is omitted; when it is a string the header is
    injected as normal.
    """

    def __init__(self, api_key: str | None, bearer_source: BearerTokenSource) -> None:
        self._api_key = api_key
        self._bearer_source = bearer_source

    def apply(self, headers: MutableMapping[str, str]) -> None:
        """Inject Authorization and (when api_key is set) X-API-KEY headers.

        Args:
            headers: Mutable header mapping to inject credentials into.
        """
        _apply_bearer(headers, self._bearer_source)
        if self._api_key is not None:
            headers["X-API-KEY"] = self._api_key


class BearerOnlyPolicy:
    """Adds Authorization (Bearer) header only.

    Used for auxiliary services that do not accept the X-API-KEY header.
    """

    def __init__(self, bearer_source: BearerTokenSource) -> None:
        self._bearer_source = bearer_source

    def apply(self, headers: MutableMapping[str, str]) -> None:
        """Inject Authorization header only.

        Args:
            headers: Mutable header mapping to inject credentials into.
        """
        _apply_bearer(headers, self._bearer_source)


class NoAuthPolicy:
    """No-op auth policy for unauthenticated endpoints."""

    def apply(self, headers: MutableMapping[str, str]) -> None:
        """Apply no authentication headers.

        Args:
            headers: Mutable header mapping (unchanged).
        """
