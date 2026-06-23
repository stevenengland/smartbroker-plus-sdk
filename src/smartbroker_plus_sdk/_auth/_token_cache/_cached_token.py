"""Immutable data container for a cached OAuth token."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Callable, Optional

from smartbroker_plus_sdk._models._auth import TokenResponse

_CURRENT_SCHEMA_VERSION = 3
_MIGRATABLE_VERSIONS = (2, 3)


@dataclass(frozen=True)
class CachedTwoFactorToken:
    """Frozen snapshot of a 2FA token nested on a ``CachedToken``.

    Args:
        id: Token identifier (UUID) returned by the token-service.
        status: Latest known token status (e.g. ``PENDING``,
            ``APPROVED``). Stored as a plain string so the cache layer
            does not depend on the API model enum.
        iat: Issued-at timestamp in epoch seconds.
        exp: Expires-at timestamp in epoch seconds.
    """

    id: str
    status: str
    iat: int
    exp: int


@dataclass(frozen=True)
class CachedToken:
    """Frozen snapshot of an OAuth token pair with expiry metadata."""

    access_token: str
    refresh_token: str
    expires_at: float
    refresh_expires_at: Optional[float] = None
    client_secret: Optional[str] = None
    two_factor: Optional[CachedTwoFactorToken] = None
    schema_version: int = _CURRENT_SCHEMA_VERSION

    def is_expired(
        self,
        now: Optional[float] = None,
        safety_margin: float = 60.0,
    ) -> bool:
        """Check whether the access token has expired (or is about to).

        Args:
            now: Wall-clock timestamp to compare against.
                Defaults to ``time.time()``.
            safety_margin: Seconds before actual expiry to treat as
                expired.

        Returns:
            ``True`` when the token should no longer be used.
        """
        if now is None:
            now = time.time()
        return now >= self.expires_at - safety_margin

    def to_dict(self) -> dict[str, object]:
        """Serialise to a plain dict suitable for JSON encoding.

        Returns:
            A dictionary with all fields.
        """
        return asdict(self)

    @classmethod
    def from_token_response(
        cls,
        resp: TokenResponse,
        *,
        now: Callable[[], float] = time.time,
        client_secret: Optional[str] = None,
        refresh_expires_at: Optional[float] = None,
    ) -> CachedToken:
        """Materialise a ``CachedToken`` from a ``TokenResponse``.

        Owns the ``expires_at = now() + expires_in`` arithmetic so
        callers never reimplement it. Only ``access_token``,
        ``refresh_token``, ``expires_at`` and the supplied
        ``client_secret`` / ``refresh_expires_at`` are set; ``two_factor``
        and ``schema_version`` fall through to the dataclass defaults.

        Args:
            resp: Token endpoint response to convert.
            now: Wall-clock source for the expiry baseline. Defaults to
                ``time.time``; inject a fixed callable for deterministic
                expiry assertions.
            client_secret: OAuth client secret to persist, or ``None``.
            refresh_expires_at: Wall-clock expiry of the refresh token,
                or ``None`` when not tracked.

        Returns:
            A new ``CachedToken``.
        """
        return cls(
            access_token=resp.access_token,
            refresh_token=resp.refresh_token,
            expires_at=now() + resp.expires_in,
            refresh_expires_at=refresh_expires_at,
            client_secret=client_secret,
        )

    @classmethod
    def from_dict(cls, payload: dict[str, object]) -> CachedToken:
        """Deserialise from a plain dict, migrating older schemas.

        Reads schema versions 2 and 3. A v2 payload is migrated by
        injecting ``two_factor=None``; the resulting instance will
        serialise as v3 on the next ``to_dict()`` call.

        Args:
            payload: Dictionary previously produced by ``to_dict()``.

        Returns:
            A new ``CachedToken`` instance.

        Raises:
            ValueError: If the schema version is unsupported or a
                required field is missing.
        """
        try:
            version = payload["schema_version"]
        except KeyError:
            raise ValueError("Missing field: schema_version")

        if version not in _MIGRATABLE_VERSIONS:
            raise ValueError(
                "Unsupported schema_version: {0}".format(version),
            )

        try:
            return cls(
                access_token=str(payload["access_token"]),
                refresh_token=str(payload["refresh_token"]),
                expires_at=float(str(payload["expires_at"])),
                refresh_expires_at=_parse_optional_float(
                    payload.get("refresh_expires_at"),
                ),
                client_secret=_parse_optional_str(
                    payload.get("client_secret"),
                ),
                two_factor=_parse_optional_two_factor(
                    payload.get("two_factor"),
                ),
                schema_version=_CURRENT_SCHEMA_VERSION,
            )
        except KeyError as exc:
            raise ValueError(
                "Missing field: {0}".format(exc),
            ) from exc


def _parse_optional_float(raw: object) -> Optional[float]:
    if raw is None:
        return None
    return float(str(raw))


def _parse_optional_str(raw: object) -> Optional[str]:
    if raw is None:
        return None
    return str(raw)


def _parse_optional_two_factor(
    raw: object,
) -> Optional[CachedTwoFactorToken]:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("two_factor must be an object or null")
    try:
        return CachedTwoFactorToken(
            id=str(raw["id"]),
            status=str(raw["status"]),
            iat=int(str(raw["iat"])),
            exp=int(str(raw["exp"])),
        )
    except KeyError as exc:
        raise ValueError(
            "Missing field in two_factor: {0}".format(exc),
        ) from exc
