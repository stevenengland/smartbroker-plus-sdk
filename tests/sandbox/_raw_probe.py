"""Authenticated raw ``GET`` transport for endpoints the SDK does not wrap.

Reconnaissance probes exercise vendor paths before an SDK method exists,
so they have to issue the request themselves. This module owns the whole
of that transport — base-URL joining, bearer construction, timeout policy
and the ``GET`` itself — so a probe module contributes only its endpoint
path and its assertions, and the four transport decisions cannot drift
apart between probes.

It also owns the diagnostics: :func:`describe`, which renders a failed
response for an assertion message without ever putting the body in the
output. Vendor error bodies are RFC 9457 documents whose ``instance``
repeats the request path, and every path these probes issue is
account-scoped, so echoing a body would write identifiers into CI logs.
"""

from __future__ import annotations

from typing import Protocol

import httpx

PROBE_TIMEOUT_S = 30.0


class RawGet(Protocol):
    """Issue an authenticated ``GET`` against a sandbox path."""

    def __call__(self, path: str, **params: str | int) -> httpx.Response:
        """Return the response for ``path`` with ``params`` as the query string.

        Args:
            path: Path below the sandbox base URL, leading slash optional.
            **params: Query parameters, sent verbatim.

        Returns:
            The raw ``httpx`` response — probes assert on the status code
            themselves, so nothing is raised for an error status.

        Raises:
            NotImplementedError: Always — this is the protocol declaration.
        """
        raise NotImplementedError


def build_raw_get(base_url: str, access_token: str) -> RawGet:
    """Return a :class:`RawGet` bound to one sandbox base URL and bearer.

    Args:
        base_url: Sandbox base URL; a trailing slash is tolerated.
        access_token: Bearer token to authorize every request with.

    Returns:
        A callable taking a path and query parameters.
    """
    headers = {"Authorization": f"Bearer {access_token}"}

    def _get(path: str, **params: str | int) -> httpx.Response:
        return httpx.get(
            f"{base_url.rstrip('/')}/{path.lstrip('/')}",
            headers=headers,
            params=params,
            timeout=PROBE_TIMEOUT_S,
        )

    return _get


def describe(response: httpx.Response) -> str:
    """Render a response for an assertion message without leaking identifiers.

    Reports the status code and nothing else. No part of the body is
    echoed, not even the RFC 9457 fields that usually read as generic
    problem-type labels: ``title`` and ``detail`` are vendor-controlled
    free text, so a drifted message such as ``Account 1234567890
    unavailable`` would put an identifier in CI logs, and nothing about
    the format guarantees it will not. Redacting instead of dropping is
    not an option here — the field redactors need the vendor swagger
    specs, which are not distributed with this repository, so a probe
    cannot depend on them being present.

    The status code is what the probes discriminate on anyway (400 versus
    404 versus 500); the surrounding assertion message carries the
    explanation.

    Args:
        response: The response to describe.

    Returns:
        A single-line description safe to write to test output.
    """
    return f"HTTP {response.status_code}"
