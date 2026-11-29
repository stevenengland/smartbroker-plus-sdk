"""Redaction of request paths for user-facing output.

A resource path interpolates the identifiers the project rules forbid
exposing — portfolio ids, account numbers, ISINs, order numbers. Exception
messages and the HTTP transport's own log lines — the retry-exhausted
WARNING on the default path, the request line and response heartbeat at
tier 1 — are user-facing output, so the path has to be reduced to its
endpoint shape before it reaches one. Tier-2+ output (the wire dump, the
resource-layer DEBUG lines) carries identifiers by documented design and
is not covered.

The rule is fail-closed: a segment survives only by being a literal the
SDK's own path builders emit. Anything else is replaced, so a new
identifier is redacted by default and a new endpoint reads with
``{id}`` in place of a word until it is added here.

Segments are matched by value, not by position: the redactor does not
know which slots of an endpoint hold identifiers, so an identifier whose
value equals one of the literals (a portfolio id ``open``, say) is kept.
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
        "token",
        "tradeability",
        "trading",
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
