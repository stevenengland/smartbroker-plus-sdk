"""Redaction of request paths for user-facing exception messages.

A resource path interpolates the identifiers the project rules forbid
exposing — portfolio ids, account numbers, ISINs, order numbers. An
exception message is user-facing output on the default path, unlike a
log record, so the path has to be reduced to its endpoint shape before
it reaches one.

The rule is fail-closed: a segment survives only by being a literal the
SDK's own path builders emit. Anything else is replaced, so a new
identifier is redacted by default and a new endpoint reads with
``{id}`` in place of a word until it is added here.
"""

import httpx

_REDACTED = "{id}"

# Every literal segment the SDK interpolates paths around. Sorted, and
# deliberately exhaustive rather than pattern-matched: identifiers are
# not reliably distinguishable from words by shape.
#
# A segment fed from a closed enum belongs here too — `open`, `executed`
# and `all` are the orders-list scope, not identifiers. Leaving them out
# reduced that endpoint to the shape of get-order-by-number.
_LITERAL_SEGMENTS = frozenset(
    (
        "account",
        "account-numbers",
        "accounttransactions",
        "all",
        "api",
        "auth",
        "b2b",
        "basic",
        "byid",
        "calculate",
        "calculate-modification",
        "costreport",
        "create",
        "exchangeMappingList",
        "executed",
        "health",
        "logout",
        "marketstate",
        "me",
        "modification-history",
        "modification-properties",
        "modify",
        "open",
        "openid-connect",
        "orders",
        "portfolios",
        "positions",
        "profiles",
        "protocol",
        "realms",
        "realtime",
        "status",
        "token",
        "token-info",
        "token-service",
        "tradeability",
        "trading",
        "transaction-service",
        "transactions",
        "v1",
        "v2",
    )
)


def redact_path(path: str) -> str:
    """Reduce a request path to its endpoint shape.

    Accepts the relative paths the resources build and the absolute URLs
    the transport passes through, keeping only the path component of the
    latter — a host and a query string are dropped rather than redacted.

    A path the URL parser rejects is redacted whole. Redaction only ever
    builds a display string, so it must not fail: it runs while another
    failure is being reported, and an exception raised here would
    replace the one being explained.

    Args:
        path: The request path or absolute URL.

    Returns:
        The path with every non-literal segment replaced by ``{id}``.
    """
    try:
        parsed = httpx.URL(path).path
    except httpx.InvalidURL:
        return _REDACTED
    segments = parsed.split("/")
    return "/".join(
        segment if not segment or segment in _LITERAL_SEGMENTS else _REDACTED
        for segment in segments
    )
