"""Tests for the health CLI command."""

from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._seeding import (
    Seeder,
)
from tests.cli._harness import (
    Sbplus,
)

_HEALTH = f"{B2B}/health"


def test_health_help(sbplus: Sbplus) -> None:
    result = sbplus("health", "--help")

    assert result.exit_code == 0
    assert "check" in result.output


def test_health_check_exits_zero(
    sbplus: Sbplus, seed: Seeder, broker: FakeBroker
) -> None:
    credential = seed.credential()
    probe = broker.on("GET", _HEALTH)

    result = sbplus("health", "check")

    assert result.exit_code == 0, result.output
    assert "API is reachable" in result.stderr
    assert probe.hits == 1
    assert probe.requests[0].url.host == "api.sand.paas.winning.wocio.de"
    assert probe.requests[0].headers["Authorization"] == (
        f"Bearer {credential.access_token}"
    )
