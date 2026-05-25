"""CredentialPreferences — persisted environment preference for a credential."""

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class CredentialPreferences:
    """Persisted environment preference for a single cached credential.

    Exactly one of ``environment`` or ``auth_base_override`` must be non-None.

    Args:
        schema_version: Schema format version; must be 1.
        environment: Named environment (``"sand"`` or ``"prod"``), or None.
        auth_base_override: Custom auth base URL, or None.
        alias: Optional user-facing label for the credential.
    """

    schema_version: int
    environment: Optional[str]
    auth_base_override: Optional[str]
    alias: Optional[str] = None

    def to_dict(self) -> dict[str, object]:
        """Serialize to a plain dict for JSON storage.

        Returns:
            Dict including ``schema_version: 1``.
        """
        return {
            "schema_version": self.schema_version,
            "environment": self.environment,
            "auth_base_override": self.auth_base_override,
            "alias": self.alias,
        }

    @classmethod
    def from_dict(cls, source: dict[str, object]) -> "CredentialPreferences":
        """Deserialize from a dict.

        Args:
            source: Raw dict, typically from JSON.

        Returns:
            A validated CredentialPreferences instance.

        Raises:
            TypeError: If ``schema_version`` is missing or not equal to 1.
            ValueError: If invariant is violated (both fields None or both set).
        """
        version = source.get("schema_version")
        if version != 1:
            raise TypeError(
                f"Unsupported or missing schema_version: {version!r}. Expected 1."
            )
        environment = source.get("environment")
        auth_base_override = source.get("auth_base_override")
        alias = source.get("alias")
        env_val = environment if isinstance(environment, str) else None
        auth_val = auth_base_override if isinstance(auth_base_override, str) else None
        alias_val = alias if isinstance(alias, str) else None
        if (env_val is None) == (auth_val is None):
            raise ValueError(
                "Exactly one of environment or auth_base_override must be set; "
                f"got environment={env_val!r}, auth_base_override={auth_val!r}"
            )
        return cls(
            schema_version=1,
            environment=env_val,
            auth_base_override=auth_val,
            alias=alias_val,
        )
