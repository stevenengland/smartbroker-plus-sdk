"""Which cached row a command may write the token it obtained over."""

import dataclasses
from typing import Optional

from smartbroker_plus_sdk import CachedToken, FileTokenCache
from smartbroker_plus_sdk._auth._token_cache._replace_outcome import (
    ReplaceOutcome,
)
from smartbroker_plus_sdk._cli._login_destination import LoginDestination
from smartbroker_plus_sdk._cli._prepared_credential import PreparedCredential
from smartbroker_plus_sdk._cli._seal import Seal
from smartbroker_plus_sdk._cli._token_snapshot import TokenSnapshot

_ONLY_DERIVED = "TokenCommit is built only by refresh_commit / login_commit."
_SEAL = Seal(_ONLY_DERIVED)


@dataclasses.dataclass(frozen=True)
class TokenCommit:
    """How a command writes a token, given the row it started from.

    The rule, decided once per command:

    * No row when the command started: the token creates it.
    * A row, and the command binds a secret it was given or prompted for:
      the token replaces whatever row is there by then, but never recreates
      one a logout removed meanwhile. A refresh that renews the row also
      requires it to still bind the issuer it was sent to, so a rotation never
      undoes a login another command made at another server meanwhile.
    * A row, and the command reuses the cached secret: the token replaces
      only the row it started from, so it never undoes a newer one another
      command saved meanwhile, such as a finished rotation.

    A commit is derived from the value the command sends its request with,
    never assembled beside it: :func:`refresh_commit` from a
    ``PreparedCredential``, :func:`login_commit` from a ``LoginDestination``.
    The row it starts from is the one that value's token and secret were
    read from, and whether it binds a secret is what the value's secret
    policy decided. Building one takes a proof private to this module.

    Attributes:
        snapshot: The command's one read of the row, before its request.
        binds_secret: Whether the command binds the secret it was given or
            prompted for, rather than reusing the cached one.
        renews: Whether the token renews the row it started from, keeping
            its binding, rather than establishing a new one as a login does.
    """

    snapshot: TokenSnapshot
    binds_secret: bool
    renews: bool
    proof: dataclasses.InitVar[object]

    def __post_init__(self, proof: object) -> None:
        _SEAL.check(proof)

    @property
    def started_from(self) -> Optional[CachedToken]:
        """The row the command started from, or ``None`` when there was none."""
        return self.snapshot.token

    def write(self, cache: FileTokenCache, token: CachedToken) -> ReplaceOutcome:
        """Write ``token`` over the row the command read, as the rule allows.

        Args:
            cache: The token cache.
            token: The token the command obtained.

        Returns:
            Whether ``token`` was saved, and if not, whether the row had
            changed or was gone.
        """
        key = self.snapshot.cache_key
        if self.started_from is None:
            cache.save(key, token)
            return ReplaceOutcome.SAVED
        expected = None if self.binds_secret else self.started_from.access_token
        return cache._replace_if(
            key,
            token,
            expected_access_token=expected,
            expected_binding=self.started_from if self.renews else None,
        )


def refresh_commit(prepared: PreparedCredential) -> TokenCommit:
    """Derive how a refresh of ``prepared`` writes its renewed token.

    Args:
        prepared: The credential the refresh sends.

    Returns:
        The commit starting from the row ``prepared`` was read from, binding
        its secret when its policy took it from the operator.
    """
    return TokenCommit(
        snapshot=prepared.target.snapshot,
        binds_secret=prepared.binds_secret,
        renews=True,
        proof=_SEAL,
    )


def login_commit(destination: LoginDestination) -> TokenCommit:
    """Derive how a browser login to ``destination`` writes its token.

    Args:
        destination: Where the login exchanges its code.

    Returns:
        The commit starting from the row ``destination`` read, creating it
        when there was none, and binding a supplied or typed secret.
    """
    return TokenCommit(
        snapshot=destination.snapshot,
        binds_secret=destination.binds_secret,
        renews=False,
        proof=_SEAL,
    )
