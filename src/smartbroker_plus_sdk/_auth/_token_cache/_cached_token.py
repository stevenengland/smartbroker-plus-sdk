"""Immutable data container for a cached OAuth token."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, replace
from typing import Callable, Optional

from smartbroker_plus_sdk._auth._session_expiry import session_expiry_from
from smartbroker_plus_sdk._auth._token_cache._issuer_binding import IssuerBinding
from smartbroker_plus_sdk._models._auth import TokenResponse

_UNBOUND_SCHEMA_VERSION = 3
_BOUND_SCHEMA_VERSION = 4
_UNBOUND_VERSIONS = (2, _UNBOUND_SCHEMA_VERSION)
_MIGRATABLE_VERSIONS = (*_UNBOUND_VERSIONS, _BOUND_SCHEMA_VERSION)
_BINDING_FIELDS = ("issuer", "environment", "alias")


@dataclass(frozen=True)
class CachedToken:
    """Frozen snapshot of an OAuth token pair with expiry metadata.

    The pair can carry the authorization server that issued it, written in
    the same record so the two never disagree. ``issuer`` is ``None`` for a
    pair whose issuer is unknown, such as one an earlier release cached.
    A pair that carries any binding data (issuer, environment or alias) is
    written as schema v4; one that carries none is written as v3, exactly
    as releases before the binding wrote it, so they keep reading it.

    Attributes:
        access_token: The bearer.
        refresh_token: The refresh token.
        expires_at: Wall-clock expiry of the bearer.
        refresh_expires_at: Wall-clock end of the session, if known.
        client_secret: The client secret the pair was obtained with.
        schema_version: The on-disk record format the pair is written as:
            4 whenever it carries binding data, otherwise the version
            given (3 by default). A 4 given without binding data reads 3.
        issuer: The authorization server base URL (ending in the realm path)
            that issued the pair, or ``None`` when unknown.
        environment: The named environment (``"sand"``/``"prod"``) the
            issuer was selected as, or ``None`` for a custom issuer.
        alias: The credential alias the login that issued the pair chose.
    """

    access_token: str
    refresh_token: str
    expires_at: float
    refresh_expires_at: Optional[float] = None
    client_secret: Optional[str] = None
    schema_version: int = _UNBOUND_SCHEMA_VERSION
    issuer: Optional[str] = None
    environment: Optional[str] = None
    alias: Optional[str] = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "schema_version", self._written_version())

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

        A pair without binding data leaves the binding keys out, so the
        record is the v3 record earlier releases wrote.

        Returns:
            A dictionary with all fields the record's schema version holds.
        """
        record = asdict(self)
        if not self._carries_binding():
            for name in _BINDING_FIELDS:
                record.pop(name)
        return record

    @classmethod
    def from_token_response(
        cls,
        resp: TokenResponse,
        *,
        now: Callable[[], float] = time.time,
        client_secret: Optional[str] = None,
        binding: Optional[IssuerBinding] = None,
    ) -> CachedToken:
        """Materialise a ``CachedToken`` from a ``TokenResponse``.

        Owns the ``expires_at = now() + expires_in`` and
        ``refresh_expires_at = now() + refresh_expires_in`` arithmetic so
        callers never reimplement it. The session expiry stays ``None``
        when the response omits ``refresh_expires_in`` or sends ``0``.

        An application that shares the token cache with ``sbplus`` passes
        the ``binding`` when it creates the row, and keeps it through
        refreshes with :meth:`renewed`. The binding is stored as given,
        like the constructor stores it. A row built without one is written
        as earlier releases wrote it.

        Args:
            resp: Token endpoint response to convert.
            now: Wall-clock source for the expiry baseline. Defaults to
                ``time.time``; inject a fixed callable for deterministic
                expiry assertions.
            client_secret: OAuth client secret to persist, or ``None``.
            binding: The authorization server that issued the pair, with
                the CLI login's environment and alias, or ``None``.

        Returns:
            A new ``CachedToken``.
        """
        received_at = now()
        return cls(
            access_token=resp.access_token,
            refresh_token=resp.refresh_token,
            expires_at=received_at + resp.expires_in,
            refresh_expires_at=session_expiry_from(
                resp.refresh_expires_in, received_at
            ),
            client_secret=client_secret,
            issuer=None if binding is None else binding.issuer,
            environment=None if binding is None else binding.environment,
            alias=None if binding is None else binding.alias,
        )

    def renewed(
        self,
        resp: TokenResponse,
        *,
        client_secret: Optional[str],
        now: Callable[[], float] = time.time,
    ) -> CachedToken:
        """Return the pair ``resp`` renews this one with, keeping its issuer.

        Args:
            resp: The token endpoint's answer to a refresh of this pair.
            client_secret: The client secret the server just accepted.
            now: Wall-clock source for the expiry baseline.

        Returns:
            A new ``CachedToken`` bound to the same issuer, environment
            and alias.
        """
        return replace(
            CachedToken.from_token_response(resp, now=now, client_secret=client_secret),
            issuer=self.issuer,
            environment=self.environment,
            alias=self.alias,
        )

    @classmethod
    def from_dict(cls, payload: dict[str, object]) -> CachedToken:
        """Deserialise from a plain dict, migrating older schemas.

        Reads schema versions 2, 3 and 4. A v2 or v3 record predates the
        issuer binding, so it loads with ``issuer`` ``None`` whatever it
        holds and serialises as v3 on the next ``to_dict()`` call; a v4
        record serialises as v4 again while it carries binding data.
        A ``two_factor`` record left by an earlier release is ignored, so
        the next save drops it.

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
                schema_version=(
                    _UNBOUND_SCHEMA_VERSION
                    if version in _UNBOUND_VERSIONS
                    else _BOUND_SCHEMA_VERSION
                ),
                **_binding_of(payload, version),
            )
        except KeyError as exc:
            raise ValueError(
                "Missing field: {0}".format(exc),
            ) from exc

    def _carries_binding(self) -> bool:
        return any(getattr(self, name) is not None for name in _BINDING_FIELDS)

    def _written_version(self) -> int:
        if self._carries_binding():
            return _BOUND_SCHEMA_VERSION
        if self.schema_version == _BOUND_SCHEMA_VERSION:
            return _UNBOUND_SCHEMA_VERSION
        return self.schema_version


def _binding_of(
    payload: dict[str, object], version: object
) -> dict[str, Optional[str]]:
    if version in _UNBOUND_VERSIONS:
        return {}
    return {name: _parse_optional_str(payload.get(name)) for name in _BINDING_FIELDS}


def _parse_optional_float(raw: object) -> Optional[float]:
    if raw is None:
        return None
    return float(str(raw))


def _parse_optional_str(raw: object) -> Optional[str]:
    if raw is None:
        return None
    return str(raw)
