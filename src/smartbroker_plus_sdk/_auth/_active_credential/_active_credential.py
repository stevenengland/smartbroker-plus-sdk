from dataclasses import dataclass


@dataclass(frozen=True)
class ActiveCredential:
    """Identifies the currently-active Smartbroker+ credential."""

    base_url: str
    client_id: str

    def to_dict(self) -> dict[str, str]:
        """Serialize to a plain dict for JSON storage."""
        return {"base_url": self.base_url, "client_id": self.client_id}

    @classmethod
    def from_dict(cls, source: dict[str, object]) -> "ActiveCredential":
        """Deserialize from a dict, raising ValueError on invalid data."""
        base_url = source.get("base_url")
        client_id = source.get("client_id")
        if not isinstance(base_url, str) or not isinstance(client_id, str):
            raise ValueError("Invalid active credential data")
        return cls(base_url=base_url, client_id=client_id)
