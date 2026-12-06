"""What ``auth logout`` does with each credential it checked.

It revokes each parsed row at the server that row binds, with what the
command read, then removes the row only while it still reads as the command
read it, so a login another process completed meanwhile is kept.
"""

from functools import partial
from typing import Callable, Union

from rich.console import Console

from smartbroker_plus_sdk import CachedToken, UnparsableRow
from smartbroker_plus_sdk._auth._credential_prefs import CredentialPreferences
from smartbroker_plus_sdk._auth._token_cache._replace_outcome import (
    ReplaceOutcome,
)
from smartbroker_plus_sdk._cli import _client_factory as factory_mod
from smartbroker_plus_sdk._cli._checked_target import CheckedTarget
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import (
    CredentialEntry,
    display_long,
    display_redacted,
    login_command,
)
from smartbroker_plus_sdk._cli._credential_stores import CredentialStores
from smartbroker_plus_sdk._cli._prepared_credential import PreparedCredential

_err = Console(stderr=True)


def _keep_description(target: CheckedTarget, stores: CredentialStores) -> None:
    """Keep a logged-out credential configured as its bound row described it.

    A bound row's server, environment and alias win over its preferences
    row, which a login that failed to write its own may have left behind.
    Logout keeps the configuration, so that row is brought in line first:
    removing the token row would otherwise bring the old description back,
    and with it an environment another credential may hold by now.
    """
    if not target.binds_issuer:
        return
    entry = target.entry
    description = CredentialPreferences(
        schema_version=1,
        environment=entry.environment,
        auth_base_override=entry.auth_base_override,
        alias=entry.alias,
    )
    if stores.prefs.load(entry.cache_key) != description:
        stores.prefs.save(entry.cache_key, description)


def clear_pointer_to(
    stores: CredentialStores, removed: list[CredentialEntry], *, unless_unset: bool
) -> None:
    """Clear the active pointer if it names a credential the logout removed.

    A pointer to a credential the logout kept, or that another command made
    active meanwhile, stays. With no pointer, ``unless_unset`` leaves the
    store alone; otherwise it is cleared, a legacy pointer file included.
    """
    active = stores.active.load()
    if active is None:
        if not unless_unset:
            stores.active.clear()
        return
    if any(
        active.base_url == entry.base_url and active.client_id == entry.client_id
        for entry in removed
    ):
        stores.active.clear()


def _keep_nothing() -> None:
    """Remove the row with its configuration as it is."""


def remove_checked(
    cli_ctx: CliContext,
    revocable: list[PreparedCredential],
    unparsable: list[CheckedTarget],
    stores: CredentialStores,
    *,
    keep_description: bool,
) -> list[CredentialEntry]:
    """Revoke each prepared credential at its own server, then remove each row.

    A row is removed only while it still reads as the command read it, and a
    bound row's description is kept (see :func:`_keep_description`) in the
    same locked step, so a login another process completed meanwhile keeps
    both its row and its preferences. The revocation is sent with what the
    command read either way. A row that did not parse has nothing to revoke
    with; it is removed all the same, with a note on stderr, unless a valid
    row replaced it meanwhile. A row that binds no authorization server,
    such as one an earlier release cached, is removed without a request, as
    the rule for such a row has it, so it gets a note rather than a warning:
    one that says its server session may still be open and how to end it.

    Args:
        cli_ctx: The CLI context, carrying the timeout.
        revocable: The parsed rows, prepared for their revocation.
        unparsable: The rows that did not parse.
        stores: The credential stores.
        keep_description: Whether a bound row's description is written to
            its preferences row before the row is removed, as a single
            logout, which keeps the configuration, does.

    Returns:
        The credentials whose rows another command replaced meanwhile, kept.
    """
    kept = [
        prepared.target.entry
        for prepared in revocable
        if not _removed_revoked(cli_ctx, prepared, stores, keep_description)
    ]
    kept.extend(
        target.entry for target in unparsable if not _removed_unparsable(target, stores)
    )
    return kept


def _removed_revoked(
    cli_ctx: CliContext,
    prepared: PreparedCredential,
    stores: CredentialStores,
    keep_description: bool,
) -> bool:
    target = prepared.target
    if target.binds_issuer:
        _revoke(cli_ctx, prepared)
    else:
        _note_removed_without_a_request(target.entry)
    before = (
        partial(_keep_description, target, stores)
        if keep_description
        else _keep_nothing
    )
    outcome = _remove_as_read(stores, target, prepared.token, before)
    return outcome is not ReplaceOutcome.ROW_CHANGED


def _removed_unparsable(target: CheckedTarget, stores: CredentialStores) -> bool:
    outcome = _remove_as_read(stores, target, UnparsableRow.ROW, _keep_nothing)
    if outcome is ReplaceOutcome.SAVED:
        _note_unreadable_removed(target.entry)
    return outcome is not ReplaceOutcome.ROW_CHANGED


def _remove_as_read(
    stores: CredentialStores,
    target: CheckedTarget,
    expected: Union[CachedToken, UnparsableRow],
    before_removal: Callable[[], None],
) -> ReplaceOutcome:
    return stores.tokens._remove_if(
        target.entry.cache_key, expected=expected, before_removal=before_removal
    )


def _note_unreadable_removed(entry: CredentialEntry) -> None:
    _err.print(
        "Warning: removed the unreadable cached login for "
        f"{display_redacted(entry)}; its server session could not be ended.",
        markup=False,
    )


def _note_removed_without_a_request(entry: CredentialEntry) -> None:
    """Say the session may outlive the row, and how to end it.

    A login joins the browser session it runs in, so the session the old
    login opened is ended only by a login in that browser session followed
    by a logout, which then sends the request this one could not. The login
    named is the one the preferences give, and those may describe another
    server than the one the old login used, so the note says the steps hold
    only at that server.
    """
    _err.print(
        f"{display_redacted(entry)} records no authorization server, so it is"
        " removed locally. No request was sent to end its server session; it"
        f" may still be open. To end it, run {login_command(entry)} in the"
        " browser session the old login opened, then 'sbplus auth logout',"
        " then log in again for a new session. That works only if the login"
        " reaches the authorization server the old login used, which nothing"
        " cached records; at another server, the old session cannot be"
        " confirmed ended.",
        markup=False,
    )


def _revoke(cli_ctx: CliContext, prepared: PreparedCredential) -> None:
    """End the server session behind ``prepared``; warn on stderr if that fails.

    Builds a bare client rather than going through ``make_client``: logout
    needs no valid bearer, and the near-end notice that ``make_client``
    prints would tell the user to log out while they are doing so. Any
    failure is reported and swallowed, because the caller removes the
    credential locally regardless. That includes the configuration error
    ``make_cached_client`` raises when no client secret is known for it:
    there is nothing to revoke with, so it becomes the warning by design.
    """
    try:
        factory_mod.make_cached_client(prepared, timeout=cli_ctx.timeout).logout()
    except Exception as exc:
        _err.print(
            f"Warning: could not end the server session for "
            f"{display_long(prepared.target.entry)}: {str(exc).rstrip('.')}."
            " The local credential is removed anyway.",
            markup=False,
        )
