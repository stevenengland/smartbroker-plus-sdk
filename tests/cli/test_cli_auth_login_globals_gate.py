"""Hard-break of global ``--base-url`` / ``--client-id`` on the auth
``refresh`` / ``logout`` / ``status`` subcommands.

Post-PRD old#397 the auth-layer selector globals are valid input only on
``auth login``. The other three subcommands resolve their target via the
positional ``[<alias>]`` and reject the globals with a shared usage
error (exit 2). Data commands keep accepting the globals because they
feed ``make_client`` rather than credential resolution.
"""

import pytest

from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._seeding import (
    SeededCredential,
    Seeder,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

_USAGE_EXIT = 2
_SHARED_MSG = (
    "--base-url and --client-id are only accepted on 'auth login'. "
    "Pass the credential alias as a positional: "
    "'sbplus auth <subcommand> <alias>'."
)


@pytest.fixture()
def prod(seed: Seeder) -> SeededCredential:
    """A logged-in production credential aliased ``prod``."""
    return seed.credential("prod")


def _assert_rejected(result: CliResult, broker: FakeBroker) -> None:
    assert result.exit_code == _USAGE_EXIT
    assert _SHARED_MSG in result.flat
    assert broker.requests == []


class TestRefreshRejectsLoginGlobals:
    """``auth refresh`` exits 2 when ``--base-url`` or ``--client-id`` is set."""

    def test_base_url_global_rejected(
        self, sbplus: Sbplus, prod: SeededCredential, broker: FakeBroker
    ) -> None:
        result = sbplus("--base-url", "https://x", "auth", "refresh")

        _assert_rejected(result, broker)

    def test_client_id_global_with_positional_alias_still_rejected(
        self, sbplus: Sbplus, prod: SeededCredential, broker: FakeBroker
    ) -> None:
        result = sbplus("--client-id", "abc", "auth", "refresh", "prod")

        _assert_rejected(result, broker)


class TestLogoutRejectsLoginGlobals:
    """``auth logout`` exits 2 when either selector global is set."""

    def test_both_globals_rejected(
        self, sbplus: Sbplus, prod: SeededCredential, broker: FakeBroker
    ) -> None:
        result = sbplus(
            "--base-url", "https://x", "--client-id", "abc", "auth", "logout"
        )

        _assert_rejected(result, broker)


class TestStatusRejectsLoginGlobals:
    """``auth status`` exits 2 when ``--base-url`` is set."""

    def test_base_url_global_rejected(
        self, sbplus: Sbplus, prod: SeededCredential, broker: FakeBroker
    ) -> None:
        result = sbplus("--base-url", "https://x", "auth", "status")

        _assert_rejected(result, broker)


class TestLoginGlobalsAreRefusedBeforeTheSelector:
    """With both a login global and a conflicting selector, the global is named."""

    @pytest.mark.parametrize("command", ["refresh", "logout", "status"])
    def test_the_usage_error_comes_first(
        self,
        sbplus: Sbplus,
        prod: SeededCredential,
        broker: FakeBroker,
        command: str,
    ) -> None:
        result = sbplus("--base-url", "https://x", "--env", "sand", "auth", command)

        _assert_rejected(result, broker)
        assert "was issued by" not in result.flat


class TestLoginStillAcceptsGlobals:
    """``auth login`` keeps the globals — the gate is not wired there."""

    def test_login_help_does_not_trip_the_gate(self, sbplus: Sbplus) -> None:
        result = sbplus("--base-url", "https://x", "auth", "login", "--help")

        assert result.exit_code == 0
        assert _SHARED_MSG not in result.flat


class TestDataCommandsUnaffected:
    """Data commands keep working with both the globals and ``--account``."""

    def test_positions_list_with_globals_and_account(
        self, sbplus: Sbplus, prod: SeededCredential, broker: FakeBroker
    ) -> None:
        route = broker.on(
            "GET",
            f"{B2B}/portfolios/{{portfolio}}/account/{{account}}/positions",
            json={"items": [], "size": 0, "total": 0},
        )

        result = sbplus(
            "--base-url",
            prod.base_url,
            "positions",
            "list",
            "--portfolio",
            "8904485001",
            "--account",
            "DE0099999999",
        )

        assert result.exit_code == 0, result.output
        assert _SHARED_MSG not in result.flat
        assert route.hits == 1
        assert route.requests[0].headers["authorization"] == (
            f"Bearer {prod.access_token}"
        )
