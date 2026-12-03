"""``auth login`` for a credential the cache already holds.

The picker and ``auth login --env`` hand over the credential they found, with
the login's one read of its token row, and it is checked like any other
command's. Its pair and secret are reused only while that row binds the
server that issued them: a valid token is activated, an expired one
refreshed. A row an earlier release cached binds none, so it is replaced by
a browser login at the server its preferences name, with a supplied or typed
secret, never the cached one.
"""

import logging
from typing import Optional

from rich.console import Console

from smartbroker_plus_sdk._auth._token_cache._replace_outcome import (
    ReplaceOutcome,
)
from smartbroker_plus_sdk._cli._cache_view import CacheView
from smartbroker_plus_sdk._cli._checked_target import CheckedTarget, check_target
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import display_redacted, redacted_url
from smartbroker_plus_sdk._cli._credential_read import CredentialRead
from smartbroker_plus_sdk._cli._credential_stores import CredentialStores
from smartbroker_plus_sdk._cli._login_completion import finish_login
from smartbroker_plus_sdk._cli._login_destination import fallback_destination
from smartbroker_plus_sdk._cli._pkce_login import run_pkce
from smartbroker_plus_sdk._cli._prepared_credential import (
    PreparedCredential,
    prepare_credential,
)
from smartbroker_plus_sdk._cli._refresh_bearer import refresh_bearer
from smartbroker_plus_sdk._cli._secret_policy import LoginFallbackPolicy, SecretPolicy

_err = Console(stderr=True)
_logger = logging.getLogger(__name__)

_CACHED_WITHOUT_ITS_SERVER = (
    "{credential} was cached by an earlier release without its authorization"
    " server, so its cached login and client secret are not reused: it is"
    " logged in to again at the authorization server {server}."
)


def log_in_existing(
    cli_ctx: CliContext,
    read: CredentialRead,
    view: CacheView,
    stores: CredentialStores,
    *,
    targeted: bool,
    manual: bool,
) -> None:
    """Activate a cached credential: its valid token, else a refresh, else a browser login.

    Args:
        cli_ctx: The CLI context, carrying any supplied client secret.
        read: The credential to log in, with the login's one read of its
            token row.
        view: What the login read, to name the command that activates it.
        stores: The token, active-pointer and preferences stores.
        targeted: Whether the caller named this credential (``--env``) rather
            than picking it from the list: ``LOGIN_TARGETED`` or
            ``LOGIN_PICKED`` chooses the secret.
        manual: Whether ``login --manual`` asked for the paste prompt at once.
    """
    target = check_target(cli_ctx, read)
    policy: LoginFallbackPolicy = (
        SecretPolicy.LOGIN_TARGETED if targeted else SecretPolicy.LOGIN_PICKED
    )
    if target.binds_issuer:
        outcome = _reuse(cli_ctx, target, policy, stores)
        if outcome is not None:
            issuer = target.require_issuer().auth_url
            finish_login(stores, view, target.entry, outcome, issuer=issuer)
            return
    elif target.snapshot.token is not None:
        _note_unbound(target)
    destination = fallback_destination(cli_ctx, target, policy)
    outcome = run_pkce(cli_ctx, destination, stores.tokens, manual=manual)
    finish_login(
        stores, view, target.entry, outcome, issuer=destination.endpoints.auth_url
    )


def _reuse(
    cli_ctx: CliContext,
    target: CheckedTarget,
    policy: LoginFallbackPolicy,
    stores: CredentialStores,
) -> Optional[ReplaceOutcome]:
    """Activate with the row's valid token, or refresh it.

    Returns:
        What became of the login's token, or ``None`` when a browser login
        has to follow.
    """
    token = target.snapshot.token
    if token is not None and not token.is_expired():
        return ReplaceOutcome.SAVED
    prepared = prepare_credential(cli_ctx, target, policy)
    if prepared is None or not prepared.token.refresh_token:
        return None
    return _try_refresh(cli_ctx, prepared, stores)


def _try_refresh(
    cli_ctx: CliContext, prepared: PreparedCredential, stores: CredentialStores
) -> Optional[ReplaceOutcome]:
    """Refresh as ``auth refresh`` does; return None on any failure.

    Login falls back to PKCE rather than surfacing the failure.
    """
    try:
        return refresh_bearer(cli_ctx, prepared, stores.tokens)
    except Exception as exc:
        _logger.info("token refresh failed; falling back to PKCE: %s", exc)
        return None


def _note_unbound(target: CheckedTarget) -> None:
    """Say why a cached row's login is not reused, naming the server to be used.

    The note comes before any secret prompt, so choosing the credential is
    choosing that server.
    """
    server = target.require_login_server()
    _err.print(
        _CACHED_WITHOUT_ITS_SERVER.format(
            credential=display_redacted(target.entry),
            server=redacted_url(server.auth_url),
        ),
        markup=False,
    )
