"""Shared request-descriptor type for sync-pure resource helpers.

Internal module. See ``_portfolios_requests.py`` for the full
pattern-setter conventions (issue #77 / PRD #65).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Optional, Union

_QueryValue = Union[str, list[str]]


@dataclass(frozen=True)
class ResourceRequest:
    """Describes an outbound HTTP request built by a resource helper.

    Fields mirror the arguments accepted by
    ``HttpTransport.request`` / ``request_list``. Response
    deserialization (single model vs list) is chosen at the dispatch
    site and is intentionally not carried here.

    Attributes:
        method: HTTP method (``"GET"``, ``"POST"``, …).
        path: URL path relative to the transport's base URL.
        json_body: Optional JSON-serializable request body.
        query_params: Optional query-string parameters.
        headers: Optional extra headers merged with the auth policy.
    """

    method: str
    path: str
    json_body: Optional[Mapping[str, object]] = None
    query_params: Optional[Mapping[str, _QueryValue]] = None
    headers: Optional[Mapping[str, str]] = None
