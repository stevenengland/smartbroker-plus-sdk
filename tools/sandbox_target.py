"""The one owner of what "the sandbox" means for every sandbox consumer.

The guarded launcher (``tools/sandbox_cli.py``), the operator login
(``tools/sandbox_login.py``), the sandbox test tier and the response capture
all decide the same three things, and they decide them here:

* **Which URLs are the sandbox.** HTTPS, and an origin the SDK declares for
  ``Environment.SAND`` or one listed in :data:`APPROVED_ORIGINS`. A hostname
  marker is not enough: a look-alike host or plain HTTP would receive the
  bearer, or the client secret and refresh token. A further origin is
  approved by a reviewed change to :data:`APPROVED_ORIGINS`, never by the
  configuration file that names the URL.
* **Where sandbox tokens live.** A directory of their own,
  :func:`sandbox_cache_dir`, below the operator's token cache. The sandbox
  credential is the only and therefore the active one there, so no
  command that reads it can reach a production login.
* **How ``SB_SANDBOX_*`` maps to ``SMARTBROKER_*``.** :func:`selector_variables`
  names the credential and its issuer; :func:`session_variables` carries the
  cache directory, the secret and the default portfolio and account.
"""

from __future__ import annotations

from pathlib import Path
from typing import Mapping, Optional
from urllib.parse import urlsplit

from smartbroker_plus_sdk import Environment, resolve_cache_dir, resolve_environment

BASE_URL_VAR = "SB_SANDBOX_BASE_URL"
CLIENT_ID_VAR = "SB_SANDBOX_CLIENT_ID"
CLIENT_SECRET_VAR = "SB_SANDBOX_CLIENT_SECRET"  # pragma: allowlist secret
PORTFOLIO_VAR = "SB_SANDBOX_PORTFOLIO_ID"
ACCOUNT_VAR = "SB_SANDBOX_ACCOUNT_NUMBER"
AUTH_BASE_URL_VAR = "SB_SANDBOX_AUTH_BASE_URL"
ENV_VAR = "SB_SANDBOX_ENV"

SANDBOX = Environment.SAND.value
CACHE_SUBDIR = "sandbox"

APPROVED_ORIGINS: frozenset[str] = frozenset()
"""Sandbox origins beyond the SDK's declared ones, as ``https://host[:port]``."""

_HTTPS = "https"
_CACHE_DIR_ENV = "SMARTBROKER_CACHE_DIR"
_CLI_PREFIX = "SMARTBROKER_"
_LOG_VARIABLE = "SBP_LOG"


def _origin(url: str) -> Optional[str]:
    parts = urlsplit(url)
    if parts.username is not None or parts.password is not None:
        return None
    try:
        port = parts.port
    except ValueError:
        return None
    if not parts.hostname:
        return None
    suffix = "" if port is None else f":{port}"
    return f"{parts.scheme}://{parts.hostname}{suffix}"


def _declared_origins() -> frozenset[str]:
    endpoints = resolve_environment(Environment.SAND)
    declared = (_origin(endpoints.api_base_url), _origin(endpoints.auth_url))
    return frozenset(origin for origin in declared if origin)


def is_sandbox_url(url: str, approved: frozenset[str] = APPROVED_ORIGINS) -> bool:
    """Report whether ``url`` is an HTTPS URL at an approved sandbox origin.

    Args:
        url: An absolute URL.
        approved: Origins accepted beyond the declared ones.

    Returns:
        ``True`` when the scheme is HTTPS, the URL carries no user info, and
        its origin is declared for the sandbox or listed in ``approved``.
    """
    if urlsplit(url).scheme != _HTTPS:
        return False
    origin = _origin(url)
    return origin is not None and origin in _declared_origins() | approved


def sandbox_cache_dir(environ: Mapping[str, str]) -> Path:
    """Return the token cache directory that holds only sandbox credentials.

    Args:
        environ: The environment the operator's cache directory is read from.

    Returns:
        The ``sandbox`` directory below the operator's token cache.
    """
    return resolve_cache_dir(flag_value=environ.get(_CACHE_DIR_ENV)) / CACHE_SUBDIR


def scrubbed_environment(environ: Mapping[str, str]) -> dict[str, str]:
    """Return ``environ`` without anything that could re-target or unmask the CLI.

    Every ``SMARTBROKER_*`` variable goes, and ``SBP_LOG``, whose trace
    tiers dump unredacted bodies.

    Args:
        environ: The inherited environment.

    Returns:
        A copy without those variables.
    """
    return {
        name: value
        for name, value in environ.items()
        if not name.startswith(_CLI_PREFIX) and name != _LOG_VARIABLE
    }


def selector_variables(values: Mapping[str, str]) -> dict[str, str]:
    """Map the sandbox credential and its issuer to the CLI's selectors.

    Args:
        values: The ``SB_SANDBOX_*`` values.

    Returns:
        ``SMARTBROKER_BASE_URL``, ``SMARTBROKER_CLIENT_ID``,
        ``SMARTBROKER_ENV`` and, when set, ``SMARTBROKER_AUTH_BASE_URL``.
    """
    env = {
        "SMARTBROKER_BASE_URL": values[BASE_URL_VAR],
        "SMARTBROKER_CLIENT_ID": values[CLIENT_ID_VAR],
        "SMARTBROKER_ENV": values.get(ENV_VAR) or SANDBOX,
    }
    auth_base_url = values.get(AUTH_BASE_URL_VAR, "")
    if auth_base_url:
        env["SMARTBROKER_AUTH_BASE_URL"] = auth_base_url
    return env


def session_variables(values: Mapping[str, str], cache_dir: Path) -> dict[str, str]:
    """Map what every sandbox command needs besides the credential selectors.

    Args:
        values: The ``SB_SANDBOX_*`` values.
        cache_dir: The sandbox token cache directory.

    Returns:
        ``SMARTBROKER_CACHE_DIR`` and ``SMARTBROKER_CLIENT_SECRET``, plus
        ``SMARTBROKER_PORTFOLIO`` and ``SMARTBROKER_ACCOUNT`` when set.
    """
    env = {
        _CACHE_DIR_ENV: str(cache_dir),
        "SMARTBROKER_CLIENT_SECRET": values[CLIENT_SECRET_VAR],
    }
    optional = (
        ("SMARTBROKER_PORTFOLIO", PORTFOLIO_VAR),
        ("SMARTBROKER_ACCOUNT", ACCOUNT_VAR),
    )
    for cli_name, sandbox_name in optional:
        if values.get(sandbox_name):
            env[cli_name] = values[sandbox_name]
    return env
