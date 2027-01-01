"""What an error response may leave on the exception raised for it.

The body of a refusal is free text from whatever answered, which need not
be the API, and a consumer logs what it finds on the exception. So the
rule is fail-closed: nothing of a body is shown unless it is known to be
safe.
"""

import json
import re
from collections.abc import Callable
from types import MappingProxyType
from typing import Optional

import httpx

from smartbroker_plus_sdk._exceptions import BaseArguments
from smartbroker_plus_sdk._path_redaction import redact_path
from smartbroker_plus_sdk._truncation import truncate_body

_MEDIA_TYPE_MAX_LENGTH = 127
_MEDIA_TYPE_NAME = "[a-z0-9][a-z0-9!#$&^_.+-]*"
_MEDIA_TYPE = re.compile("{0}/{0}".format(_MEDIA_TYPE_NAME))

_MASK = "***"
_EXCERPT_LIMIT = 2000

_TIMESTAMP = re.compile(
    "[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}"
    "([.][0-9]{1,9})?(Z|[+-][0-9]{2}:?[0-9]{2})?"
)
_ABSOLUTE_PATH = re.compile("/(?!/)[!-~]*")
_LOWEST_STATUS = 100
_HIGHEST_STATUS = 599

# A fixed list, so what is shown does not change with the Python version
# the way ``http.HTTPStatus`` does; older and newer wordings both occur.
_REASON_PHRASES = frozenset(
    (
        "Bad Request",
        "Unauthorized",
        "Payment Required",
        "Forbidden",
        "Not Found",
        "Method Not Allowed",
        "Not Acceptable",
        "Proxy Authentication Required",
        "Request Timeout",
        "Conflict",
        "Gone",
        "Length Required",
        "Precondition Failed",
        "Request Entity Too Large",
        "Payload Too Large",
        "Content Too Large",
        "Request-URI Too Long",
        "URI Too Long",
        "Unsupported Media Type",
        "Requested Range Not Satisfiable",
        "Range Not Satisfiable",
        "Expectation Failed",
        "Misdirected Request",
        "Unprocessable Entity",
        "Unprocessable Content",
        "Locked",
        "Failed Dependency",
        "Too Early",
        "Upgrade Required",
        "Precondition Required",
        "Too Many Requests",
        "Request Header Fields Too Large",
        "Unavailable For Legal Reasons",
        "Internal Server Error",
        "Not Implemented",
        "Bad Gateway",
        "Service Unavailable",
        "Gateway Timeout",
        "HTTP Version Not Supported",
        "Variant Also Negotiates",
        "Insufficient Storage",
        "Loop Detected",
        "Not Extended",
        "Network Authentication Required",
    )
)
_OAUTH_ERROR_CODES = frozenset(
    (
        "invalid_request",
        "invalid_client",
        "invalid_grant",
        "unauthorized_client",
        "unsupported_grant_type",
        "invalid_scope",
        "invalid_token",
        "insufficient_scope",
    )
)
# Fields vendors commonly send: the name says something, the value may
# name a person or an account.
_MASKED_FIELDS = (
    "message",
    "detail",
    "title",
    "type",
    "instance",
    "code",
    "errorCode",
    "messageKey",
    "properties",
    "errors",
    "error_description",
    "reason",
    "exception",
    "trace",
    "requestId",
    "request_id",
    "traceId",
    "correlationId",
)


def media_type(response: httpx.Response) -> Optional[str]:
    """The ``type/subtype`` of the response, lower-cased.

    Args:
        response: The HTTP response.

    Returns:
        The media type without parameters, or ``None`` when the header is
        missing, malformed or longer than a media type may be.
    """
    header = response.headers.get("content-type", "")
    candidate = header.split(";", 1)[0].strip(" \t").lower()
    if len(candidate) > _MEDIA_TYPE_MAX_LENGTH:
        return None
    return candidate if _MEDIA_TYPE.fullmatch(candidate) else None


def _masked(field_value: object) -> str:
    return _MASK


def _timestamp_or_mask(field_value: object) -> str:
    if isinstance(field_value, str) and _TIMESTAMP.fullmatch(field_value):
        return field_value
    return _MASK


def _status_or_mask(field_value: object) -> object:
    if isinstance(field_value, bool) or not isinstance(field_value, int):
        return _MASK
    if _LOWEST_STATUS <= field_value <= _HIGHEST_STATUS:
        return field_value
    return _MASK


def _error_or_mask(field_value: object) -> str:
    if not isinstance(field_value, str):
        return _MASK
    known = field_value in _REASON_PHRASES or field_value in _OAUTH_ERROR_CODES
    return field_value if known else _MASK


def _path_or_mask(field_value: object) -> str:
    if isinstance(field_value, str) and _ABSOLUTE_PATH.fullmatch(field_value):
        return redact_path(field_value)
    return _MASK


_SHOWN_AS: MappingProxyType[str, Callable[[object], object]] = MappingProxyType(
    {
        "timestamp": _timestamp_or_mask,
        "status": _status_or_mask,
        "error": _error_or_mask,
        "path": _path_or_mask,
        **dict.fromkeys(_MASKED_FIELDS, _masked),
    }
)


def _known_safe_json(body: dict[str, object]) -> str:
    shown = {
        name: _SHOWN_AS[name](field_value)
        for name, field_value in body.items()
        if name in _SHOWN_AS
    }
    other_fields = len(body) - len(shown)
    if other_fields:
        shown["other_fields"] = other_fields
    return json.dumps(shown)


def _decoded_json(response: httpx.Response) -> object:
    try:
        return response.json()
    except RecursionError as error:
        raise ValueError("body is nested too deeply to decode") from error


def json_object(response: httpx.Response) -> Optional[dict[str, object]]:
    """The body as a JSON object.

    Args:
        response: The HTTP response.

    Returns:
        The object, or ``None`` when the body is anything else or was
        never read.
    """
    try:
        body = _decoded_json(response)
    except (ValueError, httpx.StreamError):
        return None
    return body if isinstance(body, dict) else None


def excerpt(response: httpx.Response) -> Optional[str]:
    """One line about the body, safe to log.

    Args:
        response: The HTTP response.

    Returns:
        The excerpt, or ``None`` when the body is empty or was never read.
    """
    try:
        raw_body = response.content
    except httpx.StreamError:
        return None
    if not raw_body:
        return None
    try:
        body = _decoded_json(response)
    except ValueError:
        return f"<not JSON, {len(raw_body)} bytes>"
    if not isinstance(body, dict):
        return f"<JSON, not an object, {len(raw_body)} bytes>"
    return truncate_body(
        _known_safe_json(body),
        limit=_EXCERPT_LIMIT,
        original_byte_count=len(raw_body),
    )


def error_response_arguments(response: httpx.Response) -> BaseArguments:
    """The base arguments for a refusal that is read as no problem document.

    Args:
        response: The error HTTP response.

    Returns:
        The wire status, the media type and the excerpt.
    """
    return BaseArguments(
        status_code=response.status_code,
        response_content_type=media_type(response),
        response_excerpt=excerpt(response),
    )
