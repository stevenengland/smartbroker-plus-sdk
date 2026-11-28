"""The shared options: one spelling, one environment variable, every command.

``--portfolio``, ``--account``, ``--exchange`` and ``--page-size`` fall back
to a ``SMARTBROKER_*`` variable; ``--page-offset`` deliberately does not. Each
is read off the rendered ``--help`` of every command that takes it, and the
variable is shown supplying the value on the request that reaches the broker.
"""

from __future__ import annotations

import pytest

from tests._fake_broker import (
    B2B,
    FakeBroker,
    Route,
)
from tests._seeding import (
    Seeder,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._help_tree import (
    panel_rows,
    walk_leaves,
)

_ENV_BOUND = {
    "--portfolio": "SMARTBROKER_PORTFOLIO",
    "--account": "SMARTBROKER_ACCOUNT",
    "--exchange": "SMARTBROKER_EXCHANGE",
    "--page-size": "SMARTBROKER_PAGE_SIZE",
}
_POSITIONS = f"{B2B}/portfolios/{{portfolio}}/positions"
_EMPTY_PAGE = {"items": [], "size": 0, "total": 0}
_REQUIRED_MARKER = "* "


def _option_rows(help_output: str) -> dict[str, str]:
    """Each option's help text, keyed by its long spelling.

    Commands with a required option prefix every row with a ``*`` column,
    so a row's first word after that marker is the spelling.
    """
    rows: dict[str, str] = {}
    current = ""
    for row in panel_rows(help_output, "Options"):
        words = row.lstrip(_REQUIRED_MARKER).split()
        if words and words[0].startswith("--"):
            current = words[0]
            rows[current] = " ".join(words[1:])
        elif current and words:
            rows[current] = f"{rows[current]} {' '.join(words)}"
    return rows


@pytest.fixture()
def option_helps(sbplus: Sbplus) -> dict[str, dict[str, str]]:
    """Every leaf command's help text per shared option it takes."""

    def help_for(path: list[str]) -> str:
        return sbplus(*path, "--help").output

    found: dict[str, dict[str, str]] = {}
    for path in walk_leaves(help_for):
        rows = _option_rows(help_for(path))
        for option in (*_ENV_BOUND, "--page-offset"):
            row = rows.get(option)
            if row is not None:
                found.setdefault(option, {})[" ".join(path)] = row
    return found


@pytest.fixture()
def positions(seed: Seeder, broker: FakeBroker) -> Route:
    """A logged-in sandbox credential and an empty positions page."""
    seed.credential()
    return broker.on("GET", _POSITIONS, json=_EMPTY_PAGE)


def test_every_command_advertises_the_options_env_var(
    option_helps: dict[str, dict[str, str]],
) -> None:
    assert set(option_helps) == {*_ENV_BOUND, "--page-offset"}
    missing = [
        f"{command} {option}"
        for option, envvar in _ENV_BOUND.items()
        for command, text in option_helps[option].items()
        if f"[env var: {envvar}]" not in text
    ]

    assert not missing, f"options without their env var: {missing}"


def test_paging_options_state_unit_default_and_binding(
    option_helps: dict[str, dict[str, str]],
) -> None:
    for command, text in option_helps["--page-offset"].items():
        assert "env var" not in text, command
        assert "row cursor" in text, command
        assert "not a page number" in text, command
        assert "[default: 1]" in text, command
    for command, text in option_helps["--page-size"].items():
        assert "[default: 20]" in text, command


def test_a_command_may_word_a_shared_option_its_own_way(
    option_helps: dict[str, dict[str, str]],
) -> None:
    assert "Account ID (V2 only)." in option_helps["--account"]["tradeability check"]
    assert "Filter by exchange." in option_helps["--exchange"]["orders list"]


def test_paging_defaults_reach_the_broker(sbplus: Sbplus, positions: Route) -> None:
    result = sbplus("positions", "list", "--portfolio", "P1")

    assert result.exit_code == 0, result.output
    requests = positions.requests
    assert len(requests) == 1
    request = requests[0]
    assert request.url.params["pageOffset"] == "1"
    assert request.url.params["pageSize"] == "20"


def test_env_vars_supply_portfolio_account_and_page_size(
    sbplus: Sbplus, broker: FakeBroker, positions: Route
) -> None:
    for_account = broker.on(
        "GET",
        f"{B2B}/portfolios/{{portfolio}}/account/{{account}}/positions",
        json=_EMPTY_PAGE,
    )

    result = sbplus(
        "positions",
        "list",
        env={
            "SMARTBROKER_PORTFOLIO": "P-ENV",
            "SMARTBROKER_ACCOUNT": "ACC-ENV",
            "SMARTBROKER_PAGE_SIZE": "50",
        },
    )

    assert result.exit_code == 0, result.output
    assert positions.hits == 0
    requests = for_account.requests
    assert len(requests) == 1
    request = requests[0]
    assert request.url.path == f"{B2B}/portfolios/P-ENV/account/ACC-ENV/positions"
    assert request.url.params["pageSize"] == "50"


def test_page_offset_ignores_the_environment(sbplus: Sbplus, positions: Route) -> None:
    result = sbplus(
        "positions",
        "list",
        "--portfolio",
        "P1",
        env={"SMARTBROKER_PAGE_OFFSET": "41"},
    )

    assert result.exit_code == 0, result.output
    requests = positions.requests
    assert len(requests) == 1
    request = requests[0]
    assert request.url.params["pageOffset"] == "1"


def test_explicit_flags_win_over_the_environment(
    sbplus: Sbplus, positions: Route
) -> None:
    result = sbplus(
        "positions",
        "list",
        "--portfolio",
        "P-FLAG",
        "--page-size",
        "5",
        env={"SMARTBROKER_PORTFOLIO": "P-ENV", "SMARTBROKER_PAGE_SIZE": "50"},
    )

    assert result.exit_code == 0, result.output
    requests = positions.requests
    assert len(requests) == 1
    request = requests[0]
    assert request.url.path == f"{B2B}/portfolios/P-FLAG/positions"
    assert request.url.params["pageSize"] == "5"
