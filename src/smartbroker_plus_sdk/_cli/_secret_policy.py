"""The secret rule: which client secret a command authenticates with.

A secret is bound to a credential only by a command that names it
(``auth login``, ``auth refresh --rotate-client-secret``). Every other command
uses the cached one, and a supplied secret may only repeat it. Each command
names its :class:`SecretPolicy`, and :func:`choose_secret` is the one place
that reads a supplied or a cached secret and applies that policy.
"""

import dataclasses
import enum
import hmac
from typing import Literal, Optional, overload

from smartbroker_plus_sdk._cli._checked_target import CheckedTarget
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import display_redacted
from smartbroker_plus_sdk._cli._exceptions import CliConfigurationError

_SUPPLIED_SECRET_DIFFERS = (
    "The client secret given with --client-secret or SMARTBROKER_CLIENT_SECRET"
    " is not the one bound to {credential}."
)
_SUPPLIED_SECRET_UNBOUND = (
    "No client secret is cached for {credential}, so the one given with"
    " --client-secret or SMARTBROKER_CLIENT_SECRET is not bound to it."
)
_ROTATE_DIFFERS = (
    " Unset it to use the bound secret, or bind the new one with '{rotate}'."
)
_ROTATE_UNBOUND = " Bind it with '{rotate}'."
_DROP_SUPPLIED = (
    " Drop --client-secret or unset SMARTBROKER_CLIENT_SECRET for this command."
)
_ROTATION_NEEDS_A_SECRET = (
    "--rotate-client-secret binds the secret given with --client-secret or"
    " SMARTBROKER_CLIENT_SECRET, and none was given."
)
_CACHED_NEEDS_A_TARGET = "{policy} chooses the secret of a checked target."
_NEW_TAKES_NO_TARGET = "LOGIN_NEW chooses the secret of a credential login creates."
_ENCODING = "utf-8"
_ENCODE_ERRORS = "surrogatepass"


class SecretPolicy(enum.Enum):
    """Which secret a command authenticates with.

    Attributes:
        REUSE_BOUND: The cached secret; a supplied one may only repeat it.
            Data commands, ``auth refresh`` and ``auth logout``.
        ROTATE: The supplied secret, which ``auth refresh
            --rotate-client-secret`` binds once the server accepts it.
        LOGIN_TARGETED: The supplied secret, else the cached one, for the
            credential ``auth login --env`` names: a rotated secret is one
            reason a refresh fails.
        LOGIN_PICKED: The cached secret only, for a credential picked from
            the login list: a supplied secret may belong to another client.
        LOGIN_NEW: The supplied secret, for a credential ``auth login``
            creates.

    Both login policies reuse the cached secret only from a row that binds
    the server that issued its pair; otherwise login asks for one.
    """

    REUSE_BOUND = "reuse-bound"
    ROTATE = "rotate"
    LOGIN_TARGETED = "login-targeted"
    LOGIN_PICKED = "login-picked"
    LOGIN_NEW = "login-new"


@dataclasses.dataclass(frozen=True)
class ChosenSecret:
    """The secret a policy chose, and whether the command binds it.

    Attributes:
        secret: The secret; empty when none is known.
        binds: Whether the secret came from the operator (supplied to this
            command, or to be typed at login's prompt) rather than from the
            cached row. Only such a secret is bound to the credential when
            the command saves its token; a reused one was read before any
            rotation that finished meanwhile.
    """

    secret: str
    binds: bool


CachedPolicy = Literal[
    SecretPolicy.REUSE_BOUND,
    SecretPolicy.ROTATE,
    SecretPolicy.LOGIN_TARGETED,
    SecretPolicy.LOGIN_PICKED,
]
"""The policies that choose a secret for a credential the cache already holds."""

LoginFallbackPolicy = Literal[SecretPolicy.LOGIN_TARGETED, SecretPolicy.LOGIN_PICKED]
"""The policies of ``auth login``'s browser fallback for an existing credential."""


@overload
def choose_secret(
    ctx: CliContext,
    policy: Literal[SecretPolicy.LOGIN_NEW],
    target: None,
    *,
    offer_rotation: bool = True,
) -> ChosenSecret: ...


@overload
def choose_secret(
    ctx: CliContext,
    policy: CachedPolicy,
    target: CheckedTarget,
    *,
    offer_rotation: bool = True,
) -> ChosenSecret: ...


def choose_secret(
    ctx: CliContext,
    policy: SecretPolicy,
    target: Optional[CheckedTarget],
    *,
    offer_rotation: bool = True,
) -> ChosenSecret:
    """Return the secret ``policy`` chooses, or refuse the supplied one.

    The type checker pairs :attr:`SecretPolicy.LOGIN_NEW` with no target and
    every other policy with a checked one; a caller that gets past it is
    refused here before any secret is read.

    Args:
        ctx: The CLI context, carrying the supplied secret, if any.
        policy: The command's secret policy.
        target: The credential the command acts on; ``None`` exactly for
            :attr:`SecretPolicy.LOGIN_NEW`. Its cached secret is read
            only from the token row the target was checked with.
        offer_rotation: Whether a :attr:`SecretPolicy.REUSE_BOUND` refusal
            may advise binding the supplied secret; ``auth logout`` passes
            ``False``. Read under no other policy.

    Returns:
        The chosen secret, empty when none is known, and whether the command
        binds it: ``ROTATE`` and ``LOGIN_NEW`` always do, ``REUSE_BOUND``
        never does, and the two login fallbacks do when they took the
        supplied secret or found none to reuse.

    Raises:
        CliConfigurationError: If the policy refuses the supplied secret, or
            rotation is asked for without one.
        ValueError: If ``target`` is given for
            :attr:`SecretPolicy.LOGIN_NEW`, or missing for any other policy.
    """
    if policy is SecretPolicy.LOGIN_NEW:
        if target is not None:
            raise ValueError(_NEW_TAKES_NO_TARGET)
        return ChosenSecret(secret=ctx.client_secret, binds=True)
    if target is None:
        raise ValueError(_CACHED_NEEDS_A_TARGET.format(policy=policy.name))
    supplied = ctx.client_secret
    token = target.snapshot.token
    cached = token.client_secret if token else None
    if policy is SecretPolicy.REUSE_BOUND:
        bound = _bound_secret(target, supplied, cached, offer_rotation=offer_rotation)
        return ChosenSecret(secret=bound, binds=False)
    if policy is SecretPolicy.ROTATE:
        if not supplied:
            raise CliConfigurationError(_ROTATION_NEEDS_A_SECRET)
        return ChosenSecret(secret=supplied, binds=True)
    if policy is SecretPolicy.LOGIN_TARGETED and supplied:
        return ChosenSecret(secret=supplied, binds=True)
    # A login reuses only a secret cached beside a pair its row binds to the
    # server that issued it. With none to reuse, login prompts, and a typed
    # secret binds.
    reusable = cached if target.binds_issuer else None
    return ChosenSecret(secret=reusable or "", binds=not reusable)


def _bound_secret(
    target: CheckedTarget,
    supplied: str,
    cached: Optional[str],
    *,
    offer_rotation: bool,
) -> str:
    """The cached secret; a supplied one that does not repeat it is refused.

    It is refused rather than ignored, because whoever exported it believes
    it is used. The refusal suggests binding the supplied secret only where
    that can work: the caller offers it, and the credential has an alias and
    a stored authorization server for ``auth refresh`` to reach. Otherwise it
    tells the operator to drop the supplied secret. It never shows a secret.
    """
    if not supplied:
        return cached or ""
    if cached and _same_secret(supplied, cached):
        return cached
    raise CliConfigurationError(
        _secret_refusal(
            target,
            differs=bool(cached),
            offer_rotation=offer_rotation and _can_rotate(target),
        )
    )


def _same_secret(supplied: str, cached: str) -> bool:
    """Compare in constant time; an undecodable exported byte cannot raise."""
    return hmac.compare_digest(
        supplied.encode(_ENCODING, _ENCODE_ERRORS),
        cached.encode(_ENCODING, _ENCODE_ERRORS),
    )


def _can_rotate(target: CheckedTarget) -> bool:
    """Whether ``auth refresh <alias> --rotate-client-secret`` can reach it."""
    return bool(target.entry.alias) and target.issuer is not None


def _secret_refusal(
    target: CheckedTarget, *, differs: bool, offer_rotation: bool
) -> str:
    entry = target.entry
    template = _SUPPLIED_SECRET_DIFFERS if differs else _SUPPLIED_SECRET_UNBOUND
    message = template.format(credential=display_redacted(entry))
    if not offer_rotation:
        return f"{message}{_DROP_SUPPLIED}"
    hint = _ROTATE_DIFFERS if differs else _ROTATE_UNBOUND
    rotate = f"sbplus auth refresh {entry.alias} --rotate-client-secret"
    return f"{message}{hint.format(rotate=rotate)}"
