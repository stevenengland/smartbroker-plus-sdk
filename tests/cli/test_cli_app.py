"""Tests for the root CLI app and help output."""

from typing import Any

import pytest

from smartbroker_plus_sdk._cli._app import app

BARE_GROUP_EXIT_CODE = 2


def test_help_lists_all_command_groups(runner: Any) -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for group in ("auth", "orders", "portfolios", "positions", "transactions"):
        assert group in result.output


def test_help_lists_global_options(runner: Any) -> None:
    result = runner.invoke(app, ["--help"])
    assert "--output" in result.output or "-o" in result.output
    assert "--cache-dir" in result.output
    assert "--verbose" in result.output or "-v" in result.output
    assert "--non-interactive" in result.output


def test_no_args_shows_help(runner: Any) -> None:
    result = runner.invoke(app, [])
    assert "auth" in result.output


def test_top_level_modifications_group_removed(runner: Any) -> None:
    help_result = runner.invoke(app, ["--help"])
    assert help_result.exit_code == 0
    assert "modifications" not in help_result.output

    invoke_result = runner.invoke(app, ["modifications", "properties", "P1", "1"])
    assert invoke_result.exit_code != 0


@pytest.mark.parametrize(
    "group_info",
    app.registered_groups,
    ids=[g.name for g in app.registered_groups],
)
def test_bare_group_shows_help(runner: Any, group_info: Any) -> None:
    result = runner.invoke(app, [group_info.name])
    assert result.exit_code == BARE_GROUP_EXIT_CODE
    assert "Usage:" in result.output
    assert group_info.typer_instance.info.help in result.output
