"""Tests for the tradeability CLI command."""

from typer.testing import CliRunner

from smartbroker_plus_api._cli._app import app

runner = CliRunner()


def test_tradeability_help() -> None:
    result = runner.invoke(app, ["tradeability", "--help"])
    assert result.exit_code == 0
    assert "check" in result.output


def test_tradeability_check_subcommand_exists() -> None:
    result = runner.invoke(app, ["tradeability", "check", "--help"])
    assert result.exit_code == 0
    assert "--portfolio" in result.output
    assert "--isin" in result.output
    assert "--account" in result.output
