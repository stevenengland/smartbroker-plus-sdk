"""Check that the sandbox token cache holds exactly the configured credential.

The guarded launcher runs every ``sbplus`` command against the directory
:func:`tools.sandbox_target.sandbox_cache_dir` names, without credential
selectors: ``auth status|refresh|logout`` act on the active credential, and
API commands take the credential from the active pointer and the issuer from
its stored preferences. That is only the sandbox if the directory says so,
so before the CLI starts this module requires that:

* the active pointer names ``SB_SANDBOX_BASE_URL|SB_SANDBOX_CLIENT_ID``;
* the token cache holds that one key and no other;
* the issuer stored for it is the one the configuration describes: the
  sandbox environment, or the configured ``SB_SANDBOX_AUTH_BASE_URL``, and
  in either case an approved sandbox origin.

The stored issuer is read through the SDK's internal preferences store: the
CLI's on-disk format has no public reader, and publishing one would make that
format part of the library's versioned surface for one development tool.
The public-surface sweep's allowance, in
``tests/architecture/_public_surface_detector.py``, names this module and
that store as its one allowance.
"""

from __future__ import annotations

from pathlib import Path

from smartbroker_plus_sdk import ActiveCredentialStore, FileTokenCache
from smartbroker_plus_sdk._auth._credential_prefs import CredentialPreferencesStore
from tools.sandbox_target import SANDBOX, is_sandbox_url

ONBOARDING_HINT = "the operator logs in with 'python -m tools.sandbox_login'"


class SandboxCredentialError(Exception):
    """The sandbox token cache cannot be used safely."""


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
            another credential, or stores an issuer the configuration does
            not describe.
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
    prefs = CredentialPreferencesStore(cache_dir).load(key)
    if prefs is None:
        raise SandboxCredentialError(
            f"no issuer is stored for the sandbox login; {ONBOARDING_HINT}"
        )
    if auth_base_url:
        issued_as_configured = prefs.auth_base_override == auth_base_url
    else:
        issued_as_configured = prefs.environment == SANDBOX
    override = prefs.auth_base_override
    if not issued_as_configured or (override and not is_sandbox_url(override)):
        raise SandboxCredentialError(
            "the sandbox login is stored against another authorization server "
            f"than .env.sandbox describes; {ONBOARDING_HINT}"
        )
