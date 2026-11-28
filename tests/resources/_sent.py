"""Assert what a resource call put on the wire.

The order resource tests state the request they expect the way the SDK
builds it: a method, a path, the query parameters and the JSON body. These
helpers hold a request :class:`tests._fake_broker.FakeBroker` recorded to
that statement, so the check reads the bytes the client actually sent.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Optional

import httpx

from tests._fake_broker import (
    FakeBroker,
    Route,
)
from tests._recorded_requests import (
    json_of,
    query_of,
)
from tests.resources._stub_credentials import (
    default_headers,
)


def _wire_value(value: object) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    return str(value)


def _expected_query(params: Optional[Mapping[str, object]]) -> dict[str, list[str]]:
    if params is None:
        return {}
    query: dict[str, list[str]] = {}
    for key, value in params.items():
        values = value if isinstance(value, (list, tuple)) else [value]
        query[key] = [_wire_value(item) for item in values]
    return query


def assert_sent(
    request: httpx.Request,
    method: str,
    path: str,
    *,
    json: object = None,
    params: Optional[Mapping[str, object]] = None,
) -> None:
    """Assert one recorded request is the call the test expects.

    Args:
        request: A request the broker recorded.
        method: The expected HTTP method.
        path: The expected URL path.
        json: The expected JSON body, or ``None`` for no body.
        params: The expected query parameters, or ``None`` for no query.
    """
    assert request.method == method
    assert request.url.path == path
    assert query_of(request) == _expected_query(params)
    if json is None:
        assert request.content == b""
    else:
        assert json_of(request) == json
    assert request.headers["Authorization"] == default_headers()["Authorization"]


def assert_sent_once(
    broker: FakeBroker,
    method: str,
    path: str,
    *,
    json: object = None,
    params: Optional[Mapping[str, object]] = None,
) -> None:
    """Assert the broker saw exactly one request, and that it is the expected one.

    Args:
        broker: The fake network the client sent through.
        method: The expected HTTP method.
        path: The expected URL path.
        json: The expected JSON body, or ``None`` for no body.
        params: The expected query parameters, or ``None`` for no query.
    """
    assert len(broker.requests) == 1, broker.requests
    assert_sent(broker.requests[0], method, path, json=json, params=params)


def expect_request(
    broker: FakeBroker,
    method: str,
    path: str,
    answer_json: object,
    *,
    json: object = None,
    params: Optional[Mapping[str, object]] = None,
) -> Route:
    """Route ``method path`` to answer only the request the test expects.

    A request that reaches the route with another query, body or bearer
    fails the test: the assertion is raised into the caller and recorded in
    :attr:`FakeBroker.errors`, as a stub keyed on its arguments would refuse
    it.

    Args:
        broker: The fake network.
        method: The expected HTTP method.
        path: The expected URL path.
        answer_json: The JSON body to answer the expected request with.
        json: The JSON body the request must carry, or ``None`` for none.
        params: The query the request must carry, or ``None`` for none.

    Returns:
        The route.
    """

    def _answer(request: httpx.Request) -> httpx.Response:
        assert_sent(request, method, path, json=json, params=params)
        return httpx.Response(200, json=answer_json)

    return broker.on(method, path, answer=_answer)
