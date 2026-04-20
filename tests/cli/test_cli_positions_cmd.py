"""Tests for the positions CLI command."""

from typer.testing import CliRunner

from smartbroker_plus_api._cli._app import app

runner = CliRunner()


def test_positions_help() -> None:
    result = runner.invoke(app, ["positions", "--help"])
    assert result.exit_code == 0
    assert "list" in result.output
    assert "get" in result.output


def test_positions_list_subcommand_exists() -> None:
    result = runner.invoke(app, ["positions", "list", "--help"])
    assert result.exit_code == 0
    assert "--portfolio" in result.output
    assert "--account" in result.output


def test_positions_get_subcommand_exists() -> None:
    result = runner.invoke(app, ["positions", "get", "--help"])
    assert result.exit_code == 0
    assert "ISIN" in result.output
    assert "--portfolio" in result.output
