"""Test-only error types for the price-guard framework.

``SpotResolutionError`` is raised by ``resolve_spot`` when the vendor
calls used to discover the spot price fail. It is intentionally rooted
at :class:`Exception` and does **not** inherit from
``SmartbrokerApiError`` — the public SDK exception hierarchy stays
narrow, and test-harness failures must not look like SDK failures to
callers.
"""

from __future__ import annotations


class SpotResolutionError(Exception):
    """Raised when ``resolve_spot`` cannot discover a spot price.

    Wraps the underlying vendor-side or transport-level cause as
    ``__cause__`` via ``raise ... from exc``.
    """
