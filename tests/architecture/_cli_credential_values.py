"""Credential values built through their producers, for the seam and rule tests."""

import pathlib
from typing import Optional

from smartbroker_plus_sdk import CachedToken, FileTokenCache
from smartbroker_plus_sdk._cli._checked_target import (  # private-import-allow: builds values via their internal producers
    CheckedTarget,
    check_target,
)
from smartbroker_plus_sdk._cli._context import (  # private-import-allow: builds values via their internal producers
    CliContext,
)
from smartbroker_plus_sdk._cli._credential import (  # private-import-allow: builds values via their internal producers
    CredentialEntry,
)
from smartbroker_plus_sdk._cli._prepared_credential import (  # private-import-allow: builds values via their internal producers
    PreparedCredential,
    prepare_credential,
)
from smartbroker_plus_sdk._cli._secret_policy import (  # private-import-allow: builds values via their internal producers
    SecretPolicy,
)
from smartbroker_plus_sdk._cli._token_snapshot import (  # private-import-allow: builds values via their internal producers
    TokenSnapshot,
    snapshot_token,
)

SECRET = "bound-secret"  # pragma: allowlist secret
SUPPLIED = "supplied-secret"  # pragma: allowlist secret


def entry(environment: str) -> CredentialEntry:
    return CredentialEntry(
        cache_key=f"https://api.example|{environment}",
        base_url="https://api.example",
        client_id=environment,
        alias=None,
        environment=environment,
        auth_base_override=None,
        is_active=True,
    )


def snapshot(
    tmp_path: pathlib.Path,
    of: CredentialEntry,
    secret: Optional[str] = SECRET,
) -> TokenSnapshot:
    """Cache a token for ``of``, with ``secret`` or none, and read it once."""
    cache = FileTokenCache(tmp_path)
    cache.save(
        of.cache_key,
        CachedToken(
            access_token="access",
            refresh_token="refresh",
            expires_at=0.0,
            client_secret=secret,
        ),
    )
    return snapshot_token(cache, of.cache_key)


def checked(
    tmp_path: pathlib.Path, read: Optional[TokenSnapshot] = None
) -> CheckedTarget:
    """The sandbox credential, checked with ``read`` or an empty row."""
    sand = entry("sand")
    row = read or snapshot_token(FileTokenCache(tmp_path), sand.cache_key)
    return check_target(CliContext(), sand, row)


def prepared(tmp_path: pathlib.Path) -> PreparedCredential:
    value = prepare_credential(
        CliContext(),
        checked(tmp_path, snapshot(tmp_path, entry("sand"))),
        SecretPolicy.REUSE_BOUND,
    )
    assert value is not None
    return value
