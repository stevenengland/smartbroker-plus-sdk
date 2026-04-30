"""Async ``httpx.AsyncBaseTransport`` that emits redacted wire-dump logs.

Wraps an inner async transport and emits one DEBUG record for the request and
one for the response on every attempt. Redaction and formatting are delegated
to :mod:`smartbroker_plus_sdk._transport._log_formatting`. Any exception raised
during formatting or emission is suppressed; the underlying response is always
returned to the caller unchanged.
"""

from __future__ import annotations

import contextlib
import logging
import time
from typing import Optional

import httpx

from smartbroker_plus_sdk._transport import _log_formatting as lf

logger = logging.getLogger(__name__)


class AsyncLoggingTransport(httpx.AsyncBaseTransport):
    """Wrap an inner :class:`httpx.AsyncBaseTransport` with wire-dump logging."""

    def __init__(self, inner: httpx.AsyncBaseTransport) -> None:
        self._inner = inner

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        """Forward the request, emitting redacted dumps around the call."""
        if logger.isEnabledFor(logging.DEBUG):
            self._emit_request(request)
            start = time.perf_counter()
            response = await self._inner.handle_async_request(request)
            await response.aread()
            elapsed = time.perf_counter() - start
            self._emit_response(response, elapsed_seconds=elapsed)
            return response
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        """Close the underlying async transport."""
        await self._inner.aclose()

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
