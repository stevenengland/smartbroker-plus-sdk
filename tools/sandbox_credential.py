"""Check that the sandbox token cache holds exactly the configured credential.

The guarded launcher runs every ``sbplus`` command against the directory
:func:`tools.sandbox_target.sandbox_cache_dir` names, without credential
selectors: ``auth status|refresh|logout`` act on the active credential, and
API commands take the credential from the active pointer and the issuer from
its stored preferences. That is only the sandbox if the directory says so,
so before the CLI starts this module requires that:

* the active pointer names ``SB_SANDBOX_BASE_URL|SB_SANDBOX_CLIENT_ID``;
* the token cache holds that one key and no other;
* the issuer its token row binds is the one the configuration describes:
  the sandbox environment, or the configured ``SB_SANDBOX_AUTH_BASE_URL``,
  and in either case an approved sandbox origin.

The issuer is read from the token row, through the public ``CachedToken``,
because that is what the CLI sends the cached pair to. The preferences file
beside it can be left over from another login of the same credential.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from smartbroker_plus_sdk import (
    ActiveCredentialStore,
    CachedToken,
    Environment,
    FileTokenCache,
    resolve_environment,
)
from tools.sandbox_target import SANDBOX, is_sandbox_url

ONBOARDING_HINT = "the operator logs in with 'python -m tools.sandbox_login'"


class SandboxCredentialError(Exception):
    """The sandbox token cache cannot be used safely."""


def issued_as_configured(token: CachedToken, auth_base_url: str) -> bool:
    """Report whether ``token`` is bound to the issuer the configuration names.

    Args:
        token: A cached sandbox token row.
        auth_base_url: The configured auth override, or an empty string for
            the sandbox environment.

    Returns:
        ``True`` when the row binds the sandbox environment's issuer, or the
        configured override as a custom issuer, at an approved sandbox
        origin. ``False`` for a row that binds no issuer at all.
    """
    if token.issuer is None:
        return False
    configured: tuple[Optional[str], str] = (
        (None, auth_base_url)
        if auth_base_url
        else (SANDBOX, resolve_environment(Environment.SAND).auth_url)
    )
    bound = (token.environment, token.issuer)
    return bound == configured and is_sandbox_url(token.issuer)


def check_sandbox_cache(
    base_url: str,
    client_id: str,
    auth_base_url: str,
    cache_dir: Path,
) -> None:
    """Refuse unless ``cache_dir`` holds only the configured sandbox credential.

    Args:
        base_url: The configured sandbox API base URL.
        client_id: The configured sandbox OAuth client id.
        auth_base_url: The configured auth override, or an empty string.
        cache_dir: The sandbox token cache directory.

    Raises:
        SandboxCredentialError: The directory has no sandbox login, holds
            another credential, or its token row binds no issuer or one the
            configuration does not describe.
    """
    key = f"{base_url}|{client_id}"
    active = ActiveCredentialStore(cache_dir).load()
    if active is None or (active.base_url, active.client_id) != (base_url, client_id):
        raise SandboxCredentialError(
            f"no active sandbox login in the sandbox cache; {ONBOARDING_HINT}"
        )
    if FileTokenCache(cache_dir).keys() != [key]:
        raise SandboxCredentialError(
            "the sandbox cache holds a credential other than the configured one; "
            f"clear it and {ONBOARDING_HINT}"
        )
    token = FileTokenCache(cache_dir).load(key)
    if token is None or token.issuer is None:
        raise SandboxCredentialError(
            f"no issuer is stored with the sandbox login; {ONBOARDING_HINT}"
        )
    if not issued_as_configured(token, auth_base_url):
        raise SandboxCredentialError(
            "the sandbox login is stored against another authorization server "
            f"than .env.sandbox describes; {ONBOARDING_HINT}"
        )
