"""The issuer rule: a cached credential paired with its stored authorization server.

:class:`CheckedTarget` is the only form in which a command hands a cached
credential on to code that acts on it, and :func:`check_target` and
:func:`check_targets` are the only places that build one. Both refuse a
selector (``--env``, ``--auth-base-url``, ``SMARTBROKER_ENV``,
``SMARTBROKER_AUTH_BASE_URL``) that resolves to another server than the one
stored for the credential, so a value of this type has passed that check.
The type enforces that at run time as well: constructing one takes a proof
private to this module, so ``dataclasses.replace``, a local alias of the class
or ``type(target)(...)`` cannot produce one for an entry the check never saw.
"""

import dataclasses
from typing import Iterable, Optional

from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import (
    CredentialEntry,
    display_redacted,
    redacted_url,
)
from smartbroker_plus_sdk._cli._environments import (
    AuthEndpoints,
    Environment,
    resolve_custom_environment,
    resolve_environment,
)
from smartbroker_plus_sdk._cli._exceptions import CliConfigurationError

_NO_STORED_ISSUER = (
    "No authorization server is stored for this credential."
    " Log in to it again with 'sbplus auth login', or with"
    " 'sbplus --auth-base-url <url> auth login' for a custom server."
)
_SELECTOR_CONFLICT = (
    "{credential} was issued by {stored}, but --env / --auth-base-url"
    " (or SMARTBROKER_ENV / SMARTBROKER_AUTH_BASE_URL) name {selected}."
    " This command would still run as that credential: unset the selector,"
    " or switch credentials with 'sbplus auth use <alias>'."
)
_ONLY_CHECKED = "CheckedTarget is built only by check_target / check_targets."
_PROOF = object()


@dataclasses.dataclass(frozen=True)
class CheckedTarget:
    """A cached credential no selector contradicts, with its stored server.

    Attributes:
        entry: The cached credential.
        issuer: The authorization server stored for it, or ``None`` when no
            server is stored.
    """

    entry: CredentialEntry
    issuer: Optional[AuthEndpoints]
    proof: dataclasses.InitVar[object]

    def __post_init__(self, proof: object) -> None:
        if proof is not _PROOF:
            raise TypeError(_ONLY_CHECKED)

    def require_issuer(self) -> AuthEndpoints:
        """Return the stored server; a credential without one cannot reach any.

        Returns:
            The endpoints of the server that issued the credential.

        Raises:
            CliConfigurationError: If no server is stored for it.
        """
        if self.issuer is None:
            raise CliConfigurationError(_NO_STORED_ISSUER)
        return self.issuer


def check_target(ctx: CliContext, entry: CredentialEntry) -> CheckedTarget:
    """Pair ``entry`` with its stored server unless a selector names another.

    The selectors choose a server for ``auth login``. A command acting on a
    cached credential may only be given ones that agree with the stored
    server, compared as resolved servers: one naming another server is
    refused before any request or store change rather than ignored, because
    whoever set it believes the command acts there. With no stored server
    there is nothing to compare, so nothing is refused here.

    Args:
        ctx: The CLI context, carrying the selectors.
        entry: The cached credential the command acts on.

    Returns:
        The checked target.

    Raises:
        CliConfigurationError: If a selector names another server.
    """
    issuer = _issuer_of(entry)
    _reject_selector_conflict(ctx, entry, issuer)
    return CheckedTarget(entry=entry, issuer=issuer, proof=_PROOF)


def check_targets(
    ctx: CliContext, entries: Iterable[CredentialEntry]
) -> list[CheckedTarget]:
    """Check every entry before returning any, as :func:`check_target` does.

    Args:
        ctx: The CLI context, carrying the selectors.
        entries: The cached credentials the command acts on.

    Returns:
        The checked targets, in the order given.

    Raises:
        CliConfigurationError: If a selector names another server than any
            one entry's own.
    """
    return [check_target(ctx, entry) for entry in entries]


def _reject_selector_conflict(
    ctx: CliContext, entry: CredentialEntry, issuer: Optional[AuthEndpoints]
) -> None:
    selected = _selected_endpoints(ctx)
    if issuer is None or selected is None or selected.auth_url == issuer.auth_url:
        return
    raise CliConfigurationError(
        _SELECTOR_CONFLICT.format(
            credential=display_redacted(entry),
            stored=redacted_url(issuer.auth_url),
            selected=redacted_url(selected.auth_url),
        )
    )


def _issuer_of(entry: CredentialEntry) -> Optional[AuthEndpoints]:
    if entry.environment:
        return resolve_environment(Environment(entry.environment))
    if entry.auth_base_override:
        return resolve_custom_environment(entry.auth_base_override)
    return None


def _selected_endpoints(ctx: CliContext) -> Optional[AuthEndpoints]:
    if ctx.environment:
        return resolve_environment(
            Environment(ctx.environment),
            override_auth_base=ctx.auth_base_override or None,
        )
    if ctx.auth_base_override:
        return resolve_custom_environment(ctx.auth_base_override)
    return None
