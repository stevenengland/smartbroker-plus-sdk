"""Tests for the root CLI app and help output."""

from typer.testing import CliRunner

from smartbroker_plus_api._cli._app import app

runner = CliRunner()


def test_help_lists_all_command_groups() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for group in ("auth", "orders", "portfolios", "positions", "transactions"):
        assert group in result.output


def test_help_lists_global_options() -> None:
    result = runner.invoke(app, ["--help"])
    assert "--output" in result.output or "-o" in result.output
    assert "--cache-dir" in result.output
    assert "--verbose" in result.output or "-v" in result.output


def test_no_args_shows_help() -> None:
    result = runner.invoke(app, [])
    assert "auth" in result.output
