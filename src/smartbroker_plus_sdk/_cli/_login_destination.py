"""Where ``auth login``'s browser exchange goes, and with which secret.

:class:`LoginDestination` pairs a credential with the authorization server
the exchange talks to, the secret it authenticates with and saves, and the
environment and alias the login saves with the pair. Only its producers
build one, and each prompts for a missing secret exactly as login always
has. Like ``CheckedTarget``, building one takes a proof private to this
module.
"""

import dataclasses
from typing import Optional, get_args

from smartbroker_plus_sdk._cli import _prompts as prompts_mod
from smartbroker_plus_sdk._cli._cache_view import CacheView
from smartbroker_plus_sdk._cli._checked_target import CheckedTarget
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import Credential, key_for
from smartbroker_plus_sdk._cli._environments import AuthEndpoints
from smartbroker_plus_sdk._cli._seal import Seal
from smartbroker_plus_sdk._cli._secret_policy import (
    LoginFallbackPolicy,
    SecretPolicy,
    choose_secret,
)
from smartbroker_plus_sdk._cli._token_snapshot import TokenSnapshot

_ONLY_PRODUCED = (
    "LoginDestination is built only by new_credential_destination"
    " / fallback_destination / named_destination."
)
_NOT_A_FALLBACK_POLICY = "{policy} does not choose the secret of a login fallback."
_FALLBACK_POLICIES = frozenset(get_args(LoginFallbackPolicy))
_SECRET_LABEL = "Client secret"  # pragma: allowlist secret
_SEAL = Seal(_ONLY_PRODUCED)


@dataclasses.dataclass(frozen=True)
class LoginDestination:
    """The credential a browser login is for, its server and its secret.

    Attributes:
        credential: The credential the exchanged token is saved for.
        endpoints: The authorization server the exchange talks to.
        secret: The secret the exchange authenticates with and saves.
        snapshot: The one read of the credential's token row: the row the
            exchanged token is written over, or ``None`` inside when login
            creates it.
        binds_secret: Whether the secret was supplied to this login or typed
            at its prompt rather than reused from the cached row.
        environment: The named environment ``endpoints`` was chosen as, or
            ``None`` for a custom server.
        alias: The alias the login saves the credential under.
    """

    credential: Credential
    endpoints: AuthEndpoints
    secret: str
    snapshot: TokenSnapshot
    binds_secret: bool
    environment: Optional[str]
    alias: Optional[str]
    proof: dataclasses.InitVar[object]

    def __post_init__(self, proof: object) -> None:
        _SEAL.check(proof)


def new_credential_destination(
    ctx: CliContext,
    credential: Credential,
    endpoints: AuthEndpoints,
    view: CacheView,
    *,
    environment: Optional[str],
) -> LoginDestination:
    """Send a new credential to the server the selectors name.

    The credential's row is read through the login's cache view once the
    secret is known, as login always has, and that read is the row the
    exchanged token is written over. The alias, which login asks for after
    this, is added by :func:`named_destination`.

    Args:
        ctx: The CLI context, carrying any supplied secret.
        credential: The credential being created.
        endpoints: The server the selectors resolve to.
        view: The login's cache view, through which the row is read.
        environment: The named environment ``endpoints`` resolve from, or
            ``None`` for a custom server.

    Returns:
        The destination, with the supplied secret or the one typed at the
        prompt, which login binds.

    Raises:
        typer.BadParameter: If no secret is supplied and none may be asked.
    """
    chosen = choose_secret(ctx, SecretPolicy.LOGIN_NEW, None)
    secret = prompts_mod.prompt_if_missing(
        chosen.secret or None, _SECRET_LABEL, secret=True
    )
    return LoginDestination(
        credential=credential,
        endpoints=endpoints,
        secret=secret,
        snapshot=view.read(key_for(credential)).snapshot,
        binds_secret=chosen.binds,
        environment=environment,
        alias=None,
        proof=_SEAL,
    )


def named_destination(destination: LoginDestination, alias: str) -> LoginDestination:
    """Return ``destination`` with the alias the login saves the credential under.

    Args:
        destination: Where the login goes, as a producer built it.
        alias: The alias the operator chose.

    Returns:
        The same destination, its server, secret and row unchanged.
    """
    return LoginDestination(
        credential=destination.credential,
        endpoints=destination.endpoints,
        secret=destination.secret,
        snapshot=destination.snapshot,
        binds_secret=destination.binds_secret,
        environment=destination.environment,
        alias=alias,
        proof=_SEAL,
    )


def fallback_destination(
    ctx: CliContext,
    target: CheckedTarget,
    policy: LoginFallbackPolicy,
) -> LoginDestination:
    """Send an existing credential back to its own server.

    That is the server its row binds or, for a row that binds none, the one
    its preferences name; the cached secret is reused only from a row that
    binds its server (see ``choose_secret``). The token is written over the
    row the target read, with the credential's environment and alias.

    Args:
        ctx: The CLI context, carrying any supplied secret.
        target: The checked credential login falls back for, with the
            login's one read of its token row.
        policy: ``LOGIN_TARGETED`` or ``LOGIN_PICKED``. Any other policy is
            a type error, and refused at run time for a caller that gets
            past the checker.

    Returns:
        The destination, with the secret the policy chose or, when it chose
        none, the one typed at the prompt, which login binds.

    Raises:
        CliConfigurationError: If the credential names no server.
        typer.BadParameter: If no secret is known and none may be asked.
        ValueError: If ``policy`` is not a fallback policy.
    """
    if policy not in _FALLBACK_POLICIES:
        raise ValueError(_NOT_A_FALLBACK_POLICY.format(policy=policy.name))
    endpoints = target.require_login_server()
    chosen = choose_secret(ctx, policy, target)
    secret = prompts_mod.prompt_if_missing(
        chosen.secret or None,
        _SECRET_LABEL,
        secret=True,
        interactive=not ctx.non_interactive,
    )
    entry = target.entry
    return LoginDestination(
        credential=Credential(base_url=entry.base_url, client_id=entry.client_id),
        endpoints=endpoints,
        secret=secret,
        snapshot=target.snapshot,
        binds_secret=chosen.binds,
        environment=entry.environment,
        alias=entry.alias,
        proof=_SEAL,
    )
