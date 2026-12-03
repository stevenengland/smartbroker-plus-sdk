"""The issuer rule: a cached credential paired with the server its token row binds.

:class:`CheckedTarget` is the only form in which a command hands a cached
credential on to code that acts on it, and :func:`check_target` and
:func:`check_targets` are the only places that build one. Both refuse a
selector (``--env``, ``--auth-base-url``, ``SMARTBROKER_ENV``,
``SMARTBROKER_AUTH_BASE_URL``) that resolves to another server than the one
the credential's token row binds, so a value of this type has passed that
check. Each takes a ``CredentialRead``, the entry paired with the one read of
its token row, and the target carries that read: whatever acts on the target
uses that row and no other, and the row is also the only source of the
server its material may reach.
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
    login_command,
    redacted_url,
    server_named,
)
from smartbroker_plus_sdk._cli._credential_read import CredentialRead
from smartbroker_plus_sdk._cli._environments import (
    AuthEndpoints,
    Environment,
    resolve_custom_environment,
    resolve_environment,
)
from smartbroker_plus_sdk._cli._exceptions import CliConfigurationError
from smartbroker_plus_sdk._cli._seal import Seal
from smartbroker_plus_sdk._cli._token_snapshot import TokenSnapshot

_NO_STORED_ISSUER = (
    "No authorization server is stored for this credential. Neither the"
    " cached login of {credential} nor its preferences name one, so its"
    " tokens and client secret are not used. Log in to it again with {login}."
)
_NO_BOUND_ISSUER = (
    "No authorization server is stored with the cached login of {credential},"
    " as with a login an earlier release cached, so its tokens and client"
    " secret are not used. Log in to it again with {login}."
)
_SELECTOR_CONFLICT = (
    "{credential} was issued by {stored}, but --env / --auth-base-url"
    " (or SMARTBROKER_ENV / SMARTBROKER_AUTH_BASE_URL) name {selected}."
    " This command would still run as that credential: unset the selector,"
    " or switch credentials with 'sbplus auth use <alias>'."
)
_ONLY_CHECKED = "CheckedTarget is built only by check_target / check_targets."
_SEAL = Seal(_ONLY_CHECKED)


@dataclasses.dataclass(frozen=True)
class CheckedTarget:
    """A cached credential no selector contradicts, with the server its row binds.

    Attributes:
        entry: The cached credential, as its read describes it: by its token
            row where the row binds it.
        issuer: The authorization server the token row binds, the only one
            its pair and secret may reach, as the read resolved it. ``None``
            without a row, or for a row that binds no server, such as one an
            earlier release cached. The server the entry's preferences name
            is consulted only to judge the selectors and to send a browser
            login (:meth:`require_login_server`).
        snapshot: The one read of the credential's own token row, the one
            it was checked with.
    """

    entry: CredentialEntry
    issuer: Optional[AuthEndpoints]
    snapshot: TokenSnapshot
    proof: dataclasses.InitVar[object]

    def __post_init__(self, proof: object) -> None:
        _SEAL.check(proof)

    @property
    def binds_issuer(self) -> bool:
        """Whether a cached row binds the server that issued its pair."""
        return self.snapshot.token is not None and self.issuer is not None

    def require_issuer(self) -> AuthEndpoints:
        """Return the server the row binds; a row that binds none reaches none.

        Returns:
            The endpoints of the server that issued the cached pair.

        Raises:
            CliConfigurationError: If no server is bound, naming the
                credential and the login that binds one.
        """
        if self.issuer is not None:
            return self.issuer
        template = (
            _NO_STORED_ISSUER if _named_server(self.entry) is None else _NO_BOUND_ISSUER
        )
        raise CliConfigurationError(
            template.format(
                credential=display_redacted(self.entry),
                login=login_command(self.entry),
            )
        )

    def require_login_server(self) -> AuthEndpoints:
        """Return the server a browser login of the credential goes to.

        That is the server the row binds or, for a row that binds none, the
        one its preferences name: a login replaces such a row.

        Returns:
            The endpoints of that server.

        Raises:
            CliConfigurationError: If neither names a server.
        """
        return _compared_server(self) or self.require_issuer()


def check_target(ctx: CliContext, read: CredentialRead) -> CheckedTarget:
    """Pair a credential with its row's server unless a selector names another.

    The selectors choose a server for ``auth login``. A command acting on a
    cached credential may only be given ones that agree with the server its
    token row binds, compared as resolved servers: one naming another server
    is refused before any request or store change rather than ignored,
    because whoever set it believes the command acts there. A row that binds
    no server is compared with the server its preferences name, the one
    ``auth status`` describes it by; with none at all, nothing is refused
    here.

    The command resolves the credential together with the read of its token
    row, and the target carries that read, so everything after the check
    uses one row.

    Args:
        ctx: The CLI context, carrying the selectors.
        read: The cached credential the command acts on, with the command's
            one read of its token row.

    Returns:
        The checked target.

    Raises:
        CliConfigurationError: If a selector names another server.
    """
    target = CheckedTarget(
        entry=read.entry,
        issuer=read.issuer,
        snapshot=read.snapshot,
        proof=_SEAL,
    )
    _reject_selector_conflict(ctx, target)
    return target


def check_targets(
    ctx: CliContext, reads: Iterable[CredentialRead]
) -> list[CheckedTarget]:
    """Check every credential before returning any, as :func:`check_target` does.

    Args:
        ctx: The CLI context, carrying the selectors.
        reads: The cached credentials the command acts on, each with the one
            read of its token row.

    Returns:
        The checked targets, in the order given.

    Raises:
        CliConfigurationError: If a selector names another server than any
            one credential's own.
    """
    return [check_target(ctx, read) for read in reads]


def _reject_selector_conflict(ctx: CliContext, target: CheckedTarget) -> None:
    compared = _compared_server(target)
    selected = _selected_endpoints(ctx)
    if compared is None or selected is None or selected.auth_url == compared.auth_url:
        return
    raise CliConfigurationError(
        _SELECTOR_CONFLICT.format(
            credential=display_redacted(target.entry),
            stored=redacted_url(compared.auth_url),
            selected=redacted_url(selected.auth_url),
        )
    )


def _compared_server(target: CheckedTarget) -> Optional[AuthEndpoints]:
    """The row's server, or for a row that binds none the one its entry names."""
    return target.issuer or _named_server(target.entry)


def _named_server(entry: CredentialEntry) -> Optional[AuthEndpoints]:
    return server_named(entry.environment, entry.auth_base_override)


def _selected_endpoints(ctx: CliContext) -> Optional[AuthEndpoints]:
    if ctx.environment:
        return resolve_environment(
            Environment(ctx.environment),
            override_auth_base=ctx.auth_base_override or None,
        )
    if ctx.auth_base_override:
        return resolve_custom_environment(ctx.auth_base_override)
    return None
