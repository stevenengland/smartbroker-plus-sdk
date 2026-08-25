"""OAuth environment resolver — Environment enum, AuthEndpoints, resolve_environment().

This module is shared across the CLI and sandbox test harness; it does not
belong inside ``_cli/``.  CLI code imports from here via the thin re-export
in ``_cli/_environments.py``.

Each environment states its endpoints as literal values. Production and
sandbox are separate estates that share no hostname structure, so there is
no template spanning both; adding an environment adds a row rather than
reusing another's shape. The production values are observed reality
supplied by a reporter — the vendor documentation mirror covers the
sandbox only — so they are pinned verbatim by the tests rather than
derived.
"""

from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Mapping, Optional

_TOKEN_SUFFIX = "/protocol/openid-connect/token"
_LOGOUT_SUFFIX = "/protocol/openid-connect/logout"

_CUSTOM_REDIRECT_URI = "http://127.0.0.1:8765/callback"


class Environment(str, Enum):
    """Supported deployment environments."""

    SAND = "sand"
    PROD = "prod"


@dataclass(frozen=True)
class _EnvironmentDeclaration:
    """The literal endpoint values one environment is deployed at."""

    api_base_url: str
    auth_base_url: str
    default_redirect_uri: str


_DECLARATIONS: Mapping[Environment, _EnvironmentDeclaration] = MappingProxyType(
    {
        Environment.SAND: _EnvironmentDeclaration(
            api_base_url="https://api.sand.paas.winning.wocio.de",
            auth_base_url="https://auth.sand.paas.winning.wocio.de/realms/smartbroker",
            default_redirect_uri="http://127.0.0.1:8765/callback",
        ),
        Environment.PROD: _EnvironmentDeclaration(
            api_base_url="https://api.smartbrokerplus.de",
            auth_base_url="https://secure.smartbrokerplus.de/realms/smartbroker",
            default_redirect_uri="http://127.0.0.1:9442/reachme",
        ),
    }
)


@dataclass(frozen=True)
class AuthEndpoints:
    """Resolved OAuth endpoint URLs for a given environment."""

    api_base_url: str
    auth_url: str
    token_url: str
    logout_url: str
    default_redirect_uri: str


def _endpoints_at(
    api_base_url: str,
    auth_base: str,
    default_redirect_uri: str,
) -> AuthEndpoints:
    """Build the endpoint set an auth server base implies."""
    return AuthEndpoints(
        api_base_url=api_base_url,
        auth_url=auth_base,
        token_url=f"{auth_base}{_TOKEN_SUFFIX}",
        logout_url=f"{auth_base}{_LOGOUT_SUFFIX}",
        default_redirect_uri=default_redirect_uri,
    )


def resolve_custom_environment(auth_base: str) -> AuthEndpoints:
    """Resolve OAuth endpoint URLs for a fully custom auth base URL.

    Used when neither the sand nor prod environment is appropriate and the
    caller supplies an explicit auth server base (e.g. a self-hosted Keycloak
    realm URL).  The API base URL is set to ``auth_base`` because no
    environment-derived API URL is available in this mode.

    A custom auth server has no loopback URI registered with it that this
    SDK knows of, so the resolved value carries the loopback the CLI has
    always listened on; an explicit redirect URI still outranks it.

    Args:
        auth_base: The auth server base URL ending in the realm path segment
            (e.g. ``https://sso.example.com/realms/myapp``).

    Returns:
        A fully populated AuthEndpoints value object.
    """
    return _endpoints_at(auth_base, auth_base, _CUSTOM_REDIRECT_URI)


def resolve_environment(
    env: Environment,
    override_auth_base: Optional[str] = None,
) -> AuthEndpoints:
    """Resolve OAuth endpoint URLs for the given environment.

    When ``override_auth_base`` is supplied it must end in
    ``/realms/<realm-name>`` (e.g. ``https://sso.example.com/realms/myapp``)
    because the token and logout URL suffixes are appended to it verbatim.
    Supplying a bare base URL (without the realm path segment) will produce
    malformed endpoint URLs.

    An override also displaces the environment's loopback: the redirect URI
    is registered with the authorization server, so once the caller names a
    different one the environment's registered URI no longer applies. The
    resolved value is then the same one ``resolve_custom_environment`` carries.

    Args:
        env: The target deployment environment.
        override_auth_base: When provided, replaces the derived auth base URL
            for auth_url, token_url, and logout_url. The api_base_url is
            always derived from env.

    Returns:
        A fully populated AuthEndpoints value object.
    """
    declared = _DECLARATIONS[env]
    if override_auth_base is None:
        return _endpoints_at(
            declared.api_base_url,
            declared.auth_base_url,
            declared.default_redirect_uri,
        )
    return _endpoints_at(
        declared.api_base_url,
        override_auth_base,
        _CUSTOM_REDIRECT_URI,
    )


def resolve_redirect_uri(explicit: str, endpoints: AuthEndpoints) -> str:
    """Pick the loopback redirect URI a login should advertise.

    The port and path differ per environment because each one registers its
    own loopback URI with its authorization server, so the default travels
    on the resolved endpoints rather than being restated by the caller.

    Args:
        explicit: The redirect URI the caller stated, empty when unset.
        endpoints: The endpoints resolved for this login.

    Returns:
        The stated redirect URI, or the resolved environment's own.
    """
    return explicit or endpoints.default_redirect_uri
