"""The Keycloak-shaped token and logout endpoints the fake network serves.

:class:`FakeAuthorizationServer` is built into every
:class:`tests._fake_broker.FakeBroker` as ``broker.oauth``: it answers any
``POST …/protocol/openid-connect/token`` and
``POST …/protocol/openid-connect/logout``, on every host, so a refresh or a
login needs no route of its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import httpx

from tests._recorded_requests import (
    form_of,
)

TOKEN_SUFFIX = "/protocol/openid-connect/token"
"""The path every token endpoint ends with."""

LOGOUT_SUFFIX = "/protocol/openid-connect/logout"
"""The path every logout endpoint ends with."""

_NO_CONTENT = 204


@dataclass(frozen=True)
class IssuedTokens:
    """One token pair the fake authorization server handed out."""

    grant_type: str
    access_token: str
    refresh_token: str
    expires_in: int
    refresh_expires_in: Optional[int]


@dataclass
class _Rejection:
    """A pending ``invalid_grant`` answer for one grant type."""

    description: str
    times: Optional[int]
    used: int = 0

    @property
    def active(self) -> bool:
        return self.times is None or self.used < self.times


class FakeAuthorizationServer:
    """The Keycloak-shaped token and logout endpoints, on every host.

    Every grant mints a fresh, numbered pair — ``access-token-1`` /
    ``refresh-token-1``, then ``-2`` … — so a test can tell a rotated pair
    from the one it seeded. :attr:`issued` lists them in order.

    ``refresh_expires_in`` is omitted from responses by default: a session
    ending within seven days makes the SDK log a WARNING, which the strict-log
    guard would report. Set :attr:`refresh_expires_in` to state one.

    Attributes:
        expires_in: ``expires_in`` of every minted pair, in seconds.
        refresh_expires_in: ``refresh_expires_in`` to send, or ``None`` to omit.
        logout_status: Status the logout endpoint answers with.
        issued: Every pair minted so far, oldest first.
        token_requests: Every request that reached the token endpoint.
        logout_requests: Every request that reached the logout endpoint.
    """

    def __init__(self) -> None:
        self.expires_in = 300
        self.refresh_expires_in: Optional[int] = None
        self.logout_status = _NO_CONTENT
        self.issued: list[IssuedTokens] = []
        self.token_requests: list[httpx.Request] = []
        self.logout_requests: list[httpx.Request] = []
        self._rejections: dict[str, _Rejection] = {}

    @property
    def latest(self) -> IssuedTokens:
        """The most recently minted pair; fails the test when there is none."""
        assert self.issued, "the fake authorization server minted no tokens"
        return self.issued[-1]

    def forms(self) -> list[dict[str, str]]:
        """The decoded form of every token-endpoint request, in order."""
        return [form_of(request) for request in self.token_requests]

    def reject_refresh(
        self,
        description: str = "Token is not active",
        *,
        times: Optional[int] = None,
    ) -> None:
        """Answer ``refresh_token`` grants with ``400 invalid_grant``.

        Args:
            description: The ``error_description``; the SDK maps
                ``"Token is not active"`` and ``"Session not active"`` to
                distinct session-invalid causes.
            times: Reject only this many grants, then mint again.
        """
        self._rejections["refresh_token"] = _Rejection(description, times)

    def reject_code(
        self,
        description: str = "Code not valid",
        *,
        times: Optional[int] = None,
    ) -> None:
        """Answer ``authorization_code`` grants with ``400 invalid_grant``.

        Args:
            description: The ``error_description`` to send.
            times: Reject only this many grants, then mint again.
        """
        self._rejections["authorization_code"] = _Rejection(description, times)

    def handles(self, request: httpx.Request) -> bool:
        """Whether ``request`` is addressed to the token or logout endpoint."""
        if request.method != "POST":
            return False
        return request.url.path.endswith((TOKEN_SUFFIX, LOGOUT_SUFFIX))

    def answer(self, request: httpx.Request) -> httpx.Response:
        """Answer a request :meth:`handles` accepted."""
        if request.url.path.endswith(LOGOUT_SUFFIX):
            self.logout_requests.append(request)
            return httpx.Response(self.logout_status)
        self.token_requests.append(request)
        grant_type = form_of(request).get("grant_type", "")
        rejection = self._rejections.get(grant_type)
        if rejection is not None and rejection.active:
            rejection.used += 1
            return httpx.Response(
                400,
                json={
                    "error": "invalid_grant",
                    "error_description": rejection.description,
                },
            )
        return httpx.Response(200, json=self._mint(grant_type))

    def _mint(self, grant_type: str) -> dict[str, object]:
        ordinal = len(self.issued) + 1
        tokens = IssuedTokens(
            grant_type=grant_type,
            access_token=f"access-token-{ordinal}",
            refresh_token=f"refresh-token-{ordinal}",
            expires_in=self.expires_in,
            refresh_expires_in=self.refresh_expires_in,
        )
        self.issued.append(tokens)
        body: dict[str, object] = {
            "access_token": tokens.access_token,
            "refresh_token": tokens.refresh_token,
            "expires_in": tokens.expires_in,
            "token_type": "Bearer",
        }
        if tokens.refresh_expires_in is not None:
            body["refresh_expires_in"] = tokens.refresh_expires_in
        return body
