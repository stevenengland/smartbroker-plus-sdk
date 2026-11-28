"""Tests for the root CLI app and help output."""

import pytest

from tests.cli._help_tree import (
    listed_commands,
    option_help,
)
from tests.cli._harness import (
    Sbplus,
)

BARE_GROUP_EXIT_CODE = 2

_GROUPS = (
    "account-transactions",
    "auth",
    "exchange-mapping",
    "orders",
    "portfolios",
    "positions",
    "tradeability",
    "cost-report",
    "health",
    "marketstate",
    "profile",
)


def test_help_lists_all_command_groups(sbplus: Sbplus) -> None:
    result = sbplus("--help")
    assert result.exit_code == 0
    for group in ("auth", "orders", "portfolios", "positions", "transactions"):
        assert group in result.output


def test_help_lists_exactly_the_registered_groups(sbplus: Sbplus) -> None:
    result = sbplus("--help")

    assert [command.name for command in listed_commands(result.output)] == list(_GROUPS)


def test_help_lists_global_options(sbplus: Sbplus) -> None:
    result = sbplus("--help")
    assert "--output" in result.output or "-o" in result.output
    assert "--cache-dir" in result.output
    assert "--verbose" in result.output or "-v" in result.output
    assert "--non-interactive" in result.output


def test_non_interactive_help_promises_only_no_automatic_relogin(
    sbplus: Sbplus,
) -> None:
    """An explicit ``auth login`` still opens a browser under the flag."""
    help_text = option_help(sbplus("--help").output, "--non-interactive")

    assert help_text
    assert "never open a browser" not in help_text
    assert "re-login" in help_text
    assert "'auth login' still opens a browser" in help_text


def test_verbose_help_mentions_all_tiers_and_sbp_log(sbplus: Sbplus) -> None:
    """-v help enumerates all three tiers and mentions SBP_LOG."""
    result = sbplus("--help")
    assert result.exit_code == 0
    assert "-vvv" in result.output
    assert "SBP_LOG" in result.output
    assert "info" in result.output
    assert "debug" in result.output
    assert "trace" in result.output


def test_no_args_shows_help(sbplus: Sbplus) -> None:
    result = sbplus()
    assert "auth" in result.output


def test_top_level_modifications_group_removed(sbplus: Sbplus) -> None:
    help_result = sbplus("--help")
    assert help_result.exit_code == 0
    assert "modifications" not in help_result.output

    invoke_result = sbplus("modifications", "properties", "P1", "1")
    assert invoke_result.exit_code != 0


@pytest.mark.parametrize("group", _GROUPS)
def test_bare_group_shows_help(sbplus: Sbplus, group: str) -> None:
    listed = {cmd.name: cmd.help for cmd in listed_commands(sbplus("--help").output)}

    result = sbplus(group)

    assert result.exit_code == BARE_GROUP_EXIT_CODE
    assert "Usage:" in result.output
    assert listed[group]
    assert listed[group] in result.output
