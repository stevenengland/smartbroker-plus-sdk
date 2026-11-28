"""The CLI carries one authentication model: the login session.

``sbplus auth 2fa`` and the ``--2fa-token`` option are gone outright, so the
CLI rejects them as it rejects any unknown spelling, before anything reaches
the broker. That no failure exits with the retired code 6 is asserted across
the wire-triggered exit-code table in ``test_cli_error_handler.py``.
"""

from __future__ import annotations

import pytest

from tests._fake_broker import (
    FakeBroker,
)
from tests._seeding import (
    Seeder,
)
from tests.cli._harness import (
    Sbplus,
)

_USAGE_ERROR = 2

_TWO_FACTOR_COMMANDS = (
    ["auth", "2fa"],
    ["auth", "2fa", "create"],
    ["auth", "2fa", "create", "--wait"],
    ["auth", "2fa", "status"],
    ["auth", "2fa", "refresh"],
)

_ORDER_COMMANDS = (
    ["orders", "place", "--order-data-file", "-", "--yes"],
    ["orders", "cancel", "ORD0001"],
    ["orders", "modification", "modify", "ORD0001", "--order-data-file", "-"],
    ["orders", "realtime", "place", "--order-data-file", "-", "--yes"],
)


@pytest.fixture()
def logged_in(seed: Seeder, broker: FakeBroker) -> FakeBroker:
    """A logged-in sandbox credential, so only the spelling can fail."""
    seed.credential()
    return broker


@pytest.mark.parametrize("argv", _TWO_FACTOR_COMMANDS, ids=" ".join)
def test_auth_2fa_is_a_usage_error(
    sbplus: Sbplus, logged_in: FakeBroker, argv: list[str]
) -> None:
    result = sbplus(*argv)

    assert result.exit_code == _USAGE_ERROR
    assert "2fa" in result.stderr
    assert logged_in.requests == []


@pytest.mark.parametrize("argv", _ORDER_COMMANDS, ids=" ".join)
def test_2fa_token_option_is_a_usage_error(
    sbplus: Sbplus, logged_in: FakeBroker, argv: list[str]
) -> None:
    result = sbplus(*argv, "--portfolio", "P1", "--2fa-token", "tok-1", input="{}")

    assert result.exit_code == _USAGE_ERROR
    assert "--2fa-token" in result.stderr
    assert logged_in.requests == []
