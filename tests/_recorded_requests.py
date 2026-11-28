"""Decode what a recorded ``httpx.Request`` carried.

Every fake network in the suite records the requests it answers; these are
the one place a test turns such a request back into the form, JSON body or
query string the client sent.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qs

import httpx


def form_of(request: httpx.Request) -> dict[str, str]:
    """Decode a form-encoded request body into single values.

    Args:
        request: A recorded request, typically an OAuth POST.

    Returns:
        Field name to its (first) value.
    """
    parsed = parse_qs(request.content.decode("utf-8"))
    return {name: values[0] for name, values in parsed.items()}


def json_of(request: httpx.Request) -> Any:
    """Decode a JSON request body.

    Args:
        request: A recorded request.

    Returns:
        The decoded body.
    """
    return json.loads(request.content.decode("utf-8"))


def query_of(request: httpx.Request) -> dict[str, list[str]]:
    """Decode the query string a recorded request carried.

    Every key maps to all its values in order, so a repeated list parameter
    and a scalar compare the same way, and the encoding is what is checked
    rather than the order of distinct keys.

    Args:
        request: A recorded request.

    Returns:
        Each query key with its values; empty when no query was sent.
    """
    params = request.url.params
    return {key: params.get_list(key) for key in params.keys()}
