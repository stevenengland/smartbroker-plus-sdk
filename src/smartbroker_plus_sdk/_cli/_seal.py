"""A construction proof that only the module holding it can give.

A guarded value (``CheckedTarget``, ``CredentialRead``, ``TokenSnapshot``,
``PreparedCredential``, ``LoginDestination``, ``TokenCommit``) takes a
``proof`` init-only field and hands it to its module's private :class:`Seal`
in ``__post_init__``. Its producers pass that seal itself as the proof, so
``dataclasses.replace``, ``copy.replace``, a local alias of the class or
``type(value)(...)`` cannot build one: none of them can name another module's
private seal, and a seal made anywhere else is a different object.
"""

import dataclasses


@dataclasses.dataclass(frozen=True, eq=False)
class Seal:
    """The proof one module gives the value only it may build.

    Attributes:
        refusal: The message of the error any other construction raises.
    """

    refusal: str

    def check(self, proof: object) -> None:
        """Refuse a construction this seal's module did not make.

        Args:
            proof: What the construction passed as its proof.

        Raises:
            TypeError: If ``proof`` is not this seal.
        """
        if proof is not self:
            raise TypeError(self.refusal)
