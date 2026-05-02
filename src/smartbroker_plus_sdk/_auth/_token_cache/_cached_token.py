"""Immutable data container for a cached OAuth token."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Optional

_CURRENT_SCHEMA_VERSION = 2


@dataclass(frozen=True)
class CachedToken:
    """Frozen snapshot of an OAuth token pair with expiry metadata."""

    access_token: str
    refresh_token: str
    expires_at: float
    refresh_expires_at: Optional[float] = None
    client_secret: Optional[str] = None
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
    def from_dict(cls, payload: dict[str, object]) -> CachedToken:
        """Deserialise from a plain dict.

        Args:
            payload: Dictionary previously produced by ``to_dict()``.

        Returns:
            A new ``CachedToken`` instance.

        Raises:
            ValueError: If the schema version does not match or a
                required field is missing.
        """
        try:
            version = payload["schema_version"]
        except KeyError:
            raise ValueError("Missing field: schema_version")

        if version != _CURRENT_SCHEMA_VERSION:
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
                schema_version=int(str(version)),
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
