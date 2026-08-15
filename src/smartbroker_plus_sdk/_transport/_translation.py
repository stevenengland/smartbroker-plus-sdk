"""The boundary that keeps ``httpx`` exceptions out of the public surface.

Every place the SDK hands a request to ``httpx`` is an egress point, and
each one has to translate or the client's own exception types reach the
caller. This module holds the translation so that the two egress points
— the HTTP transport and the OAuth client — share one definition of
what is caught and what it becomes, rather than growing two.

It deliberately depends on nothing but the exception hierarchy, the
status mapping and path redaction. Both callers can import it without
importing each other.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

import httpx

from smartbroker_plus_sdk._error_mapping import exception_for_response
from smartbroker_plus_sdk._exceptions import NetworkError, SmartbrokerApiError
from smartbroker_plus_sdk._transport._path_redaction import redact_path

# What the boundary translates. `httpx.HTTPError` reads like "every
# error httpx raises" and is not: `InvalidURL`, `CookieConflict` and the
# `StreamError` family descend from `Exception` or `RuntimeError`
# instead, so each has to be named or it crosses the boundary raw.
CLIENT_FAILURES = (
    httpx.HTTPError,
    httpx.InvalidURL,
    httpx.CookieConflict,
    httpx.StreamError,
)
# The client failures a replay can fix. Everything else `httpx` raises
# is deterministic: the same request produces the same failure, so a
# retry only delays the report and hides the cause behind a
# retry-exhaustion message.
_RETRYABLE_CAUSES = (httpx.ConnectError, httpx.TimeoutException)


def as_network_error(method: str, path: str, exc: Exception) -> NetworkError:
    """Wrap a client-side HTTP failure as the hierarchy's transport member.

    The path is reduced to its endpoint shape first: an exception message
    is user-facing output, and a resource path carries the identifiers
    the project rules forbid exposing.

    Args:
        method: HTTP method of the failed request.
        path: URL path of the failed request.
        exc: The originating client exception.

    Returns:
        A :class:`NetworkError` naming the request that failed.
    """
    return NetworkError(
        f"{method} {redact_path(path)} failed: {exc}",
        retryable=isinstance(exc, _RETRYABLE_CAUSES),
    )


StatusErrorMapper = Callable[[httpx.Response], SmartbrokerApiError]


@contextmanager
def translating(
    method: str,
    path: str,
    *,
    on_status_error: StatusErrorMapper = exception_for_response,
) -> Iterator[None]:
    """Translate the client's own failures inside the block.

    Wrap every call that reaches ``httpx`` in this. On the transport it
    covers applying the auth policy as well as sending the request,
    because a policy that resolves a bearer reaches the token endpoint
    through a client of its own, and a failure there belongs to the
    request that provoked it.

    Args:
        method: HTTP method of the request being dispatched.
        path: URL path of the request being dispatched.
        on_status_error: How to map an error the caller's own client
            raised for. Defaults to the status mapping the API uses.
            The token endpoint overrides it, because its errors are
            grant-aware and mapping them by status alone would answer a
            dead session with a member of the wrong family.

    Yields:
        Nothing; the block runs with translation in force.

    Raises:
        SmartbrokerApiError: In place of any ``httpx`` failure. An error
            that carries a response maps through *on_status_error*; one
            that never reached a response becomes a
            :class:`NetworkError`.
    """
    try:
        yield
    except httpx.HTTPStatusError as exc:
        raise on_status_error(exc.response) from exc
    except CLIENT_FAILURES as exc:
        raise as_network_error(method, path, exc) from exc
