"""Pure helpers and module-level constants for wire-dump log formatting.

This module contains only pure functions and module-level constants
(plus a single setter that mutates one module-level default). It has
no behavior beyond redaction, body decoding, and limit resolution.
The transport class in ``_logging_transport`` consumes these helpers
to produce the visual format described in the PRD/slice.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from typing import Iterable, Optional, Sequence
from urllib.parse import parse_qsl, urlencode

logger = logging.getLogger(__name__)

# ── constants ─────────────────────────────────────────────────────────────────

REDACTION_PLACEHOLDER = "***"

SENSITIVE_HEADER_NAMES = frozenset(
    name.lower()
    for name in (
        "Authorization",
        "Proxy-Authorization",
        "Cookie",
        "X-API-KEY",
        # Retired from the SDK's own requests, but a custom integration or
        # an upstream may still send or echo it.
        "X-2FA-TOKEN",
    )
)

SENSITIVE_BODY_KEYS = frozenset(
    (
        "client_secret",
        "refresh_token",
        "access_token",
        "id_token",
        "code",
        "code_verifier",
    )
)

INTRINSIC_DEFAULT_BODY_LIMIT = 2000

BODY_LIMIT_ENV_VAR = "SMARTBROKER_LOG_BODY_LIMIT"

TRUNCATION_SUFFIX_TEMPLATE = "… (truncated, {byte_count} bytes total)"

_FORM_URLENCODED_CONTENT_TYPE = "application/x-www-form-urlencoded"
_JSON_CONTENT_TYPE_TOKEN = "json"

# ── module-level mutable default (for CLI -vvv / tests) ──────────────────────


class _BodyLimitState:
    """Holder for the module-level default body limit.

    Wrapping the default in a class attribute keeps the rebinding off
    the module namespace (so ``WPS122``/``WPS407`` do not fire) while
    preserving process-global state for the CLI-vvv / library-consumer
    behavior described by the slice.
    """

    current: Optional[int] = INTRINSIC_DEFAULT_BODY_LIMIT


def set_default_body_limit(limit: Optional[int]) -> None:
    """Set the module-level default body limit.

    Args:
        limit: New default. ``None`` means unlimited; a positive integer
            sets that limit; ``0`` means unlimited (per the env-var
            semantics, mirrored here for symmetry).
    """
    if limit is not None and limit <= 0:
        _BodyLimitState.current = None
    else:
        _BodyLimitState.current = limit


def resolve_body_limit() -> Optional[int]:
    """Resolve the effective body limit.

    Precedence: ``SMARTBROKER_LOG_BODY_LIMIT`` env var (when set to a
    valid integer) wins over the module default. ``0`` in the env var
    means unlimited. Empty / unset / non-integer falls through to the
    module default. Module default of ``None`` also means unlimited.
    """
    module_default = _BodyLimitState.current
    raw = os.environ.get(BODY_LIMIT_ENV_VAR)
    if raw is not None and raw != "":
        try:
            parsed = int(raw)
        except ValueError:
            return module_default
        if parsed <= 0:
            return None
        return parsed
    return module_default


# ── header redaction ──────────────────────────────────────────────────────────


def redact_headers(
    headers: Iterable[tuple[str, str]],
) -> list[tuple[str, str]]:
    """Return a new list of header tuples with sensitive values replaced.

    Matching is case-insensitive on the header name. Insertion order is
    preserved.
    """
    return [
        (
            name,
            (
                REDACTION_PLACEHOLDER
                if name.lower() in SENSITIVE_HEADER_NAMES
                else header_value
            ),
        )
        for name, header_value in headers
    ]


# ── body redaction ────────────────────────────────────────────────────────────


def redact_json(payload: object) -> object:
    """Return a deep copy of ``payload`` with sensitive keys replaced.

    Recursively walks dicts and lists. Non-container values pass through
    unchanged. Sensitive keys are replaced with
    :data:`REDACTION_PLACEHOLDER`.
    """
    if isinstance(payload, dict):
        return {
            key: (
                REDACTION_PLACEHOLDER
                if key in SENSITIVE_BODY_KEYS
                else redact_json(payload_value)
            )
            for key, payload_value in payload.items()
        }
    if isinstance(payload, list):
        return [redact_json(entry) for entry in payload]
    return payload


def redact_form_urlencoded(body: str) -> str:
    """Decode a form-urlencoded body, redact sensitive keys, re-encode.

    The placeholder ``***`` is intentionally left unencoded so the dump
    is human-readable; non-sensitive values keep their original encoding.
    """
    pairs = parse_qsl(body, keep_blank_values=True)
    parts: list[str] = []
    for key, raw_value in pairs:
        if key in SENSITIVE_BODY_KEYS:
            parts.append(f"{key}={REDACTION_PLACEHOLDER}")
        else:
            parts.append(urlencode([(key, raw_value)]))
    return "&".join(parts)


# ── body decoding / formatting ───────────────────────────────────────────────


def is_empty_body(body: Optional[bytes]) -> bool:
    """Return True if the body is absent or zero-length."""
    return body is None or len(body) == 0


def _is_form_urlencoded(content_type: Optional[str]) -> bool:
    if not content_type:
        return False
    return (
        content_type.split(";", 1)[0].strip().lower() == _FORM_URLENCODED_CONTENT_TYPE
    )


def _is_json(content_type: Optional[str]) -> bool:
    if not content_type:
        return False
    return _JSON_CONTENT_TYPE_TOKEN in content_type.lower()


def format_body(body: Optional[bytes], *, content_type: Optional[str]) -> str:
    """Format a request/response body for wire-dump display.

    JSON content is parsed, redacted, and re-rendered with ``indent=2``.
    Malformed JSON falls back to the raw decoded text. Form-urlencoded
    content is decoded, redacted, and re-rendered as ``key=value&...``.
    Other text decodes to UTF-8. Binary content is rendered as
    ``<binary, N bytes>``.
    """
    if body is None:
        return ""
    if _is_json(content_type):
        return _format_json_body(body)
    if _is_form_urlencoded(content_type):
        return redact_form_urlencoded(_decode_text_or_empty(body))
    return _format_text_body(body)


def _format_json_body(body: bytes) -> str:
    decoded = _decode_text_or_none(body)
    if decoded is None:
        return f"<binary, {len(body)} bytes>"
    try:
        parsed = json.loads(decoded)
    except (json.JSONDecodeError, ValueError):
        return decoded
    return json.dumps(redact_json(parsed), indent=2, ensure_ascii=False)


def _format_text_body(body: bytes) -> str:
    decoded = _decode_text_or_none(body)
    if decoded is None:
        return f"<binary, {len(body)} bytes>"
    return decoded


def _decode_text_or_none(body: bytes) -> Optional[str]:
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _decode_text_or_empty(body: bytes) -> str:
    return _decode_text_or_none(body) or ""


# ── truncation ────────────────────────────────────────────────────────────────


def truncate_body(text: str, *, limit: Optional[int], original_byte_count: int) -> str:
    """Truncate ``text`` to ``limit`` characters, appending the suffix.

    ``limit=None`` disables truncation. The suffix records the original
    byte count of the full body, not the character count of the truncated
    text.
    """
    if limit is None:
        return text
    if len(text) <= limit:
        return text
    suffix = TRUNCATION_SUFFIX_TEMPLATE.format(byte_count=original_byte_count)
    return text[:limit] + suffix


# ── visual formatting ─────────────────────────────────────────────────────────


def format_request_dump(
    method: str,
    url: str,
    headers: Sequence[tuple[str, str]],
    body: Optional[bytes],
    *,
    content_type: Optional[str],
) -> str:
    """Render the request side of the wire dump.

    Visual format:

        --> METHOD URL
            headers:
              name: value
              ...
            body:
              <indented payload>
    """
    lines = [f"--> {method} {url}", "    headers:"]
    for name, header_value in redact_headers(headers):
        lines.append(f"      {name}: {header_value}")
    body_block = _render_body_block(body, content_type=content_type)
    if body_block is not None:
        lines.append("    body:")
        lines.append(body_block)
    return "\n".join(lines)


@dataclass(frozen=True)
class ResponseDump:
    """Inputs for :func:`format_response_dump`.

    Bundled into a single value so the renderer keeps a small parameter
    list and callers construct the dump descriptor in one place.
    """

    status_code: int
    reason_phrase: str
    elapsed_seconds: float
    size_bytes: int
    headers: Sequence[tuple[str, str]]
    body: Optional[bytes]
    content_type: Optional[str]


def format_response_dump(dump: ResponseDump) -> str:
    """Render the response side of the wire dump.

    Visual format:

        <-- STATUS REASON elapsed_s (size_bytes)
            headers:
              name: value
              ...
            body:
              <indented payload>
    """
    head = (
        f"<-- {dump.status_code} {dump.reason_phrase} "
        f"{dump.elapsed_seconds:.3f}s ({dump.size_bytes})"
    )
    lines = [head, "    headers:"]
    for name, header_value in redact_headers(dump.headers):
        lines.append(f"      {name}: {header_value}")
    body_block = _render_body_block(dump.body, content_type=dump.content_type)
    if body_block is not None:
        lines.append("    body:")
        lines.append(body_block)
    return "\n".join(lines)


def _render_body_block(
    body: Optional[bytes], *, content_type: Optional[str]
) -> Optional[str]:
    """Return the indented body block, or ``None`` if the body is empty."""
    if is_empty_body(body) or body is None:
        return None
    rendered = format_body(body, content_type=content_type)
    truncated = truncate_body(
        rendered,
        limit=resolve_body_limit(),
        original_byte_count=len(body),
    )
    lines_to_indent = truncated.splitlines() if truncated.splitlines() else [""]
    return "\n".join(f"      {line}" for line in lines_to_indent)
