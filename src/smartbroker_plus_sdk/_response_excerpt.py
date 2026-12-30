"""What an error response may leave on the exception raised for it.

The body of a refusal is free text from whatever answered, which need not
be the API, and a consumer logs what it finds on the exception. So the
rule is fail-closed: nothing of a body is shown unless it is known to be
safe.
"""

import json
import re
from typing import Optional

import httpx

_MEDIA_TYPE_MAX_LENGTH = 127
_MEDIA_TYPE_NAME = "[a-z0-9][a-z0-9!#$&^_.+-]*"
_MEDIA_TYPE = re.compile("{0}/{0}".format(_MEDIA_TYPE_NAME))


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


def _decoded_json(response: httpx.Response) -> object:
    return response.json()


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
    return json.dumps({"other_fields": len(body)} if body else {})
