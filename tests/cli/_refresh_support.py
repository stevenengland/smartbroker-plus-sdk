"""What the ``auth refresh`` tests share: the seeded credentials and their labels."""

from tests._fake_broker import (
    B2B,
)
from tests._seeding import (
    SeededCredential,
    Seeder,
)
from tests._token_state import (
    EXPIRED,
)

BASE_URL = "http://api.example.com"
CACHED_SECRET = "cli-secret"  # pragma: allowlist secret
SAND_AUTH_HOST = "auth.sand.paas.winning.wocio.de"
SAND_TOKEN_PATH = "/realms/smartbroker/protocol/openid-connect/token"
CANCEL_PATH = f"{B2B}/portfolios/P1/orders/ord-1"
ROTATED_SECRET = "rotated-secret"  # pragma: allowlist secret
ROTATE = "--rotate-client-secret"
ACTIVE_LABEL = f"sand (active-client @ {BASE_URL})"
NAMED_LABEL = f"named (named-client @ {BASE_URL})"


def seed_active(seed: Seeder, alias: str = "sand") -> SeededCredential:
    return seed.credential(
        "sand",
        base_url=BASE_URL,
        client_id="active-client",
        alias=alias,
        token=EXPIRED,
        client_secret=CACHED_SECRET,
    )


def seed_named(
    seed: Seeder, client_secret: str | None = CACHED_SECRET
) -> SeededCredential:
    return seed.credential(
        "sand",
        base_url=BASE_URL,
        client_id="named-client",
        alias="named",
        active=False,
        token=EXPIRED,
        client_secret=client_secret,
    )
