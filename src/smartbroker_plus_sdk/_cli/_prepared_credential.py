"""A cached credential's target, token and secret, prepared together.

Every function that sends or saves a cached credential's material takes one
:class:`PreparedCredential`, or, like ``make_client``, builds one first.
:func:`prepare_credential` is the only place that builds one: from a
``CheckedTarget`` (the issuer rule has passed, with the one read of the
target's own row), the token that read found, and the secret its
``SecretPolicy`` chooses (the secret rule has passed). A target, a token and a
secret belonging to different credentials therefore cannot reach a sink
together. The type checker holds the sinks to the bound value and the policy
to the cached-credential ones; the row comes only through the target, whose
producer checked it was read for that credential. Like ``CheckedTarget``,
building one takes a proof private to this module.
"""

import dataclasses
from typing import Optional, get_args

from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk._cli._checked_target import CheckedTarget
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._seal import Seal
from smartbroker_plus_sdk._cli._secret_policy import CachedPolicy, choose_secret

_ONLY_PREPARED = "PreparedCredential is built only by prepare_credential."
_NOT_A_CACHED_POLICY = "{policy} does not choose the secret of a cached credential."
_CACHED_POLICIES = frozenset(get_args(CachedPolicy))
_SEAL = Seal(_ONLY_PREPARED)


@dataclasses.dataclass(frozen=True)
class PreparedCredential:
    """A cached credential ready for a request to its authorization server.

    Attributes:
        target: The credential, checked against the selectors, with the
            server its token row binds.
        token: The token its target's snapshot read.
        secret: The secret its policy chose; empty when none is known.
        binds_secret: Whether the policy took the secret from the operator
            rather than from the cached row, so saving the token binds it.
    """

    target: CheckedTarget
    token: CachedToken
    secret: str
    binds_secret: bool
    proof: dataclasses.InitVar[object]

    def __post_init__(self, proof: object) -> None:
        _SEAL.check(proof)


def prepare_credential(
    ctx: CliContext,
    target: CheckedTarget,
    policy: CachedPolicy,
    *,
    offer_rotation: bool = True,
) -> Optional[PreparedCredential]:
    """Bind ``target``, the token it was read with and the secret ``policy`` chooses.

    The policy is applied here, before any request, so a refused secret
    stops the command before it sends or saves anything.

    Args:
        ctx: The CLI context, carrying any supplied secret.
        target: The checked credential, with the one read of its token row.
        policy: The command's secret policy. ``LOGIN_NEW`` is a type error,
            and refused at run time for a caller that gets past the checker.
        offer_rotation: Passed to the policy; ``auth logout`` passes
            ``False``.

    Returns:
        The prepared credential, or ``None`` when no token is cached.

    Raises:
        CliConfigurationError: If the policy refuses the supplied secret.
        ValueError: If ``policy`` is ``LOGIN_NEW``.
    """
    if policy not in _CACHED_POLICIES:
        raise ValueError(_NOT_A_CACHED_POLICY.format(policy=policy.name))
    token = target.snapshot.token
    if token is None:
        return None
    chosen = choose_secret(ctx, policy, target, offer_rotation=offer_rotation)
    return PreparedCredential(
        target=target,
        token=token,
        secret=chosen.secret,
        binds_secret=chosen.binds,
        proof=_SEAL,
    )
