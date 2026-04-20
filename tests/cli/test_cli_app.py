"""Tests for the root CLI app and help output."""

from typing import Any

from smartbroker_plus_api._cli._app import app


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


def test_no_args_shows_help(runner: Any) -> None:
    result = runner.invoke(app, [])
    assert "auth" in result.output
