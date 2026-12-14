"""How an auth subcommand turns its positional ``<alias>`` into a credential.

The one resolver behind ``auth logout``, ``auth refresh``, ``auth status``
and ``auth use``: a raw cache key (anything containing ``|``) is refused
before any lookup (old#401, old#402), and an alias no credential carries exits 1
with the resolver's own message. Each resolved credential comes with the one
read of its token row (see ``CacheView.read``).
"""

from typing import Optional

from smartbroker_plus_sdk._cli._cache_view import CacheView
from smartbroker_plus_sdk._cli._credential import AliasResolutionError
from smartbroker_plus_sdk._cli._credential_read import CredentialRead
from smartbroker_plus_sdk._cli._output import exit_with_error


def reject_raw_key(alias: str, command: str) -> None:
    """Exit 1 if ``alias`` has the shape of a raw cache key.

    Args:
        alias: The alias the operator typed.
        command: The subcommand, as the message names it (``use``, …).
    """
    if "|" in alias:
        exit_with_error(
            f"'{alias}' looks like a raw cache key; "
            f"auth {command} accepts a credential alias — see 'sbplus auth list'"
        )


def named_in(view: CacheView, alias: str) -> CredentialRead:
    """The credential ``alias`` names; exit 1 if none does.

    Args:
        view: The command's cache view.
        alias: An alias that passed :func:`reject_raw_key`.

    Returns:
        The credential, with its read.
    """
    try:
        return view.named(alias)
    except AliasResolutionError as exc:
        exit_with_error(str(exc))


def named_target(view: CacheView, alias: str, command: str) -> CredentialRead:
    """The credential ``alias`` names, refusing a raw cache key first.

    Args:
        view: The command's cache view.
        alias: The positional alias.
        command: The subcommand, as the raw-key message names it.

    Returns:
        The credential, with its read.
    """
    reject_raw_key(alias, command)
    return named_in(view, alias)


def chosen_target(
    view: CacheView, alias: Optional[str], command: str, *, none_active: str
) -> CredentialRead:
    """The credential ``alias`` names, or the active one when it names none.

    Args:
        view: The command's cache view.
        alias: The positional alias, or ``None``.
        command: The subcommand, as the raw-key message names it.
        none_active: The message to exit 1 with when no alias is given and
            no credential is active.

    Returns:
        The credential, with its read.
    """
    if alias is None:
        return view.active() or exit_with_error(none_active)
    return named_target(view, alias, command)
