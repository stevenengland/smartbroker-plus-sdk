# GENERATED FROM _logging_transport_async.py — DO NOT EDIT.
# Run `python tools/unasync.py` to regenerate after editing the source.
"""``httpx`` transport that emits redacted wire-dump logs.

Wraps an inner transport and emits one DEBUG record for the request and
one for the response on every attempt. Redaction and formatting are
delegated to :mod:`smartbroker_plus_sdk._transport._log_formatting`.
Any exception raised during formatting or emission is suppressed; the
underlying response is always returned to the caller unchanged.
"""

from __future__ import annotations

import contextlib
import logging
import time
from typing import Optional

import httpx

from smartbroker_plus_sdk._transport import _log_formatting as lf

logger = logging.getLogger(__name__)


class LoggingTransport(httpx.BaseTransport):
    """Wrap an inner ``httpx`` transport with wire-dump logging."""

    def __init__(self, inner: httpx.BaseTransport) -> None:
        self._inner = inner

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        """Forward the request, emitting redacted dumps around the call."""
        if logger.isEnabledFor(logging.DEBUG):
            self._emit_request(request)
            start = time.perf_counter()
            response = self._inner.handle_request(request)
            response.read()
            elapsed = time.perf_counter() - start
            self._emit_response(response, elapsed_seconds=elapsed)
            return response
        return self._inner.handle_request(request)

    def close(self) -> None:
        """Close the underlying transport."""
        self._inner.close()

    def _emit_request(self, request: httpx.Request) -> None:
        with contextlib.suppress(Exception):
            request_body: Optional[bytes]
            try:
                request_body = request.content
            except httpx.RequestNotRead:
                request_body = None
            content_type = request.headers.get("content-type")
            dump = lf.format_request_dump(
                method=request.method,
                url=str(request.url),
                headers=list(request.headers.items()),
                body=request_body,
                content_type=content_type,
            )
            logger.debug(dump)

    def _emit_response(
        self,
        response: httpx.Response,
        *,
        elapsed_seconds: float,
    ) -> None:
        with contextlib.suppress(Exception):
            content_type = response.headers.get("content-type")
            body = response.content
            dump = lf.format_response_dump(
                lf.ResponseDump(
                    status_code=response.status_code,
                    reason_phrase=response.reason_phrase,
                    elapsed_seconds=elapsed_seconds,
                    size_bytes=len(body),
                    headers=list(response.headers.items()),
                    body=body,
                    content_type=content_type,
                )
            )
            logger.debug(dump)
