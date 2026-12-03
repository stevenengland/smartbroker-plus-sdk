"""What ``auth login`` does once its token row, the login's commit, is written.

The token row carries the pair, the secret, the authorization server that
issued the pair and the login's environment and alias, so the login is
complete once it is written. The preferences row and the active pointer
follow as separate steps: a failure of either is reported as itself, and as
one that left the login saved.
"""

from typing import Optional

import typer

from smartbroker_plus_sdk import ActiveCredential, CachedToken
from smartbroker_plus_sdk._auth._credential_prefs import CredentialPreferences
from smartbroker_plus_sdk._auth._token_cache._replace_outcome import (
    ReplaceOutcome,
)
from smartbroker_plus_sdk._cli._cache_view import CacheView
from smartbroker_plus_sdk._cli._commit_report import logged_out_meanwhile, report_commit
from smartbroker_plus_sdk._cli._credential import (
    CredentialEntry,
    bound_server,
    display_long,
    display_redacted,
    login_command,
)
from smartbroker_plus_sdk._cli._credential_stores import CredentialStores
from smartbroker_plus_sdk._cli._output import print_error

_PREFERENCES_NOT_WRITTEN = (
    "Saved {credential}, but could not write its preferences: {reason}."
    " Its server and alias are read from the saved login, so the login is"
    " complete without them."
)
_NOW_ACTIVE = " It is now the active credential, so commands run as this login."
_SUPERSEDED = (
    "Another command logged {credential} in at another authorization server"
    " meanwhile; its tokens were kept, and it was not made the active"
    " credential. Run {command} to log in to it here again."
)
_NOT_ACTIVATED = (
    "Saved {credential}, but could not make it the active credential:"
    " {reason}. Run {command} to activate it."
)


def set_active(stores: CredentialStores, entry: CredentialEntry) -> None:
    """Point the active credential at ``entry``.

    Args:
        stores: The credential stores.
        entry: The credential to activate.
    """
    stores.active.save(
        ActiveCredential(base_url=entry.base_url, client_id=entry.client_id)
    )


def finish_login(
    stores: CredentialStores,
    view: CacheView,
    entry: CredentialEntry,
    outcome: ReplaceOutcome,
    *,
    issuer: str,
) -> None:
    """Activate ``entry`` unless a logout removed it, then report the outcome.

    A row another command replaced meanwhile is activated only while it
    still binds ``issuer``, verified as every read verifies a binding, and
    judged together with the activation under the token cache's lock. A
    winner bound to another server, to none, or unreadable is not the
    credential the operator logged in to, so it is kept but left inactive;
    one a logout removed meanwhile leaves nothing to activate.

    Args:
        stores: The credential stores.
        view: What the login read, to name the command that activates it.
        entry: The credential the login's row now holds.
        outcome: What the cache did with the login's token.
        issuer: The authorization server the login was sent to.

    Raises:
        typer.Exit: With 1 when the activation failed, or the row it would
            activate was logged in at another server meanwhile.
        AuthenticationError: When the row was removed meanwhile.
    """
    if outcome is ReplaceOutcome.ROW_CHANGED:
        failure = _activate_winner(stores, view, entry, issuer)
    elif outcome is ReplaceOutcome.SAVED:
        failure = _activate(stores, view, entry)
    else:
        failure = None
    if failure is not None:
        print_error(failure)
        raise typer.Exit(1)
    report_commit(entry, outcome, success=f"Logged in as {display_long(entry)}")


def finish_new_login(
    stores: CredentialStores,
    view: CacheView,
    entry: CredentialEntry,
    prefs: CredentialPreferences,
    outcome: ReplaceOutcome,
    *,
    issuer: str,
) -> None:
    """Write the new login's preferences row, activate it, and report.

    Both steps are attempted whatever the other does: activation does not
    need the preferences row, because the cache view reads the server and
    alias from the saved token row.

    Args:
        stores: The credential stores.
        view: What the login read, to name the command that activates it.
        entry: The credential the login saved.
        prefs: Its preferences row.
        outcome: What the cache did with the login's token.
        issuer: The authorization server the login was sent to.

    Raises:
        typer.Exit: With 1 when either step failed after the row was saved.
    """
    if outcome is not ReplaceOutcome.SAVED:
        finish_login(stores, view, entry, outcome, issuer=issuer)
        return
    unsaved: Optional[Exception] = None
    try:
        stores.prefs.save(entry.cache_key, prefs)
    except OSError as exc:
        unsaved = exc
    not_activated = _activate(stores, view, entry)
    if unsaved is not None:
        message = _PREFERENCES_NOT_WRITTEN.format(
            credential=display_redacted(entry), reason=_reason(unsaved)
        )
        print_error(message if not_activated else f"{message}{_NOW_ACTIVE}")
    if not_activated is not None:
        print_error(not_activated)
    if unsaved is not None or not_activated is not None:
        raise typer.Exit(1)
    report_commit(entry, outcome, success=f"Logged in as {display_long(entry)}")


def _activate_winner(
    stores: CredentialStores, view: CacheView, entry: CredentialEntry, issuer: str
) -> Optional[str]:
    """Activate the row the login lost to, if it verifiably binds ``issuer``.

    Returns:
        Why it was not activated, or ``None`` once it is.

    Raises:
        AuthenticationError: When the row is gone.
    """
    tokens = stores.tokens
    with tokens._locked():
        winner = tokens.read_row(entry.cache_key)
        if winner is None:
            raise logged_out_meanwhile(entry)
        server = bound_server(winner) if isinstance(winner, CachedToken) else None
        if server is None or server.auth_url != issuer:
            return _SUPERSEDED.format(
                credential=display_redacted(entry), command=login_command(entry)
            )
        return _activate(stores, view, entry)


def _activate(
    stores: CredentialStores, view: CacheView, entry: CredentialEntry
) -> Optional[str]:
    """Activate a saved credential; return why that failed, or ``None``."""
    try:
        set_active(stores, entry)
    except OSError as exc:
        return _NOT_ACTIVATED.format(
            credential=display_redacted(entry),
            reason=_reason(exc),
            command=_activation_command(view, entry),
        )
    return None


def _activation_command(view: CacheView, entry: CredentialEntry) -> str:
    """The quoted command that makes ``entry``, and no other credential, active.

    ``auth use`` names a credential by alias, but a reserved alias resolves
    by its environment's canonical API URL, so it is offered only when the
    alias names ``entry`` itself, its saved row binding it. Otherwise the
    login that targets the credential reuses its saved login and activates
    it.
    """
    if entry.alias and view.would_name(entry.alias, entry):
        return f"'sbplus auth use {entry.alias}'"
    return login_command(entry)


def _reason(exc: Exception) -> str:
    return str(exc).rstrip(".")
