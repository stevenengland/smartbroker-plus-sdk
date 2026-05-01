"""OAuth environment resolver — Environment enum, AuthEndpoints, resolve().

This module is shared across the CLI and sandbox test harness; it does not
belong inside ``_cli/``.  CLI code imports from here via the thin re-export
in ``_cli/_environments.py``.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Optional

_REALM = "smartbroker"
_API_URL = "https://api.{env}.paas.winning.wocio.de"
_AUTH_BASE_URL = "https://auth.{env}.paas.winning.wocio.de/realms/{realm}"
_TOKEN_SUFFIX = "/protocol/openid-connect/token"
_LOGOUT_SUFFIX = "/protocol/openid-connect/logout"


class Environment(str, Enum):
    """Supported deployment environments."""

    SAND = "sand"
    PROD = "prod"


@dataclass(frozen=True)
class AuthEndpoints:
    """Resolved OAuth endpoint URLs for a given environment."""

    api_base_url: str
    auth_url: str
    token_url: str
    logout_url: str


def resolve_custom(auth_base: str) -> AuthEndpoints:
    """Resolve OAuth endpoint URLs for a fully custom auth base URL.

    Used when neither the sand nor prod environment is appropriate and the
    caller supplies an explicit auth server base (e.g. a self-hosted Keycloak
    realm URL).  The API base URL is set to ``auth_base`` because no
    environment-derived API URL is available in this mode.

    Args:
        auth_base: The auth server base URL ending in the realm path segment
            (e.g. ``https://sso.example.com/realms/myapp``).

    Returns:
        A fully populated AuthEndpoints value object.
    """
    return AuthEndpoints(
        api_base_url=auth_base,
        auth_url=auth_base,
        token_url=f"{auth_base}{_TOKEN_SUFFIX}",
        logout_url=f"{auth_base}{_LOGOUT_SUFFIX}",
    )


def resolve(
    env: Environment,
    override_auth_base: Optional[str] = None,
) -> AuthEndpoints:
    """Resolve OAuth endpoint URLs for the given environment.

    When ``override_auth_base`` is supplied it must end in
    ``/realms/<realm-name>`` (e.g. ``https://sso.example.com/realms/myapp``)
    because the token and logout URL suffixes are appended to it verbatim.
    Supplying a bare base URL (without the realm path segment) will produce
    malformed endpoint URLs.

    Args:
        env: The target deployment environment.
        override_auth_base: When provided, replaces the derived auth base URL
            for auth_url, token_url, and logout_url. The api_base_url is
            always derived from env.

    Returns:
        A fully populated AuthEndpoints value object.
    """
    api_base_url = _API_URL.format(env=env.value)
    auth_base = (
        _AUTH_BASE_URL.format(env=env.value, realm=_REALM)
        if override_auth_base is None
        else override_auth_base
    )
    return AuthEndpoints(
        api_base_url=api_base_url,
        auth_url=auth_base,
        token_url=f"{auth_base}{_TOKEN_SUFFIX}",
        logout_url=f"{auth_base}{_LOGOUT_SUFFIX}",
    )
