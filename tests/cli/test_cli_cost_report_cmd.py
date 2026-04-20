"""Tests for the cost report CLI command."""

from typer.testing import CliRunner

from smartbroker_plus_api._cli._app import app

runner = CliRunner()


def test_cost_report_help() -> None:
    result = runner.invoke(app, ["cost-report", "--help"])
    assert result.exit_code == 0
    assert "estimate" in result.output


def test_cost_report_estimate_subcommand_exists() -> None:
    result = runner.invoke(app, ["cost-report", "estimate", "--help"])
    assert result.exit_code == 0
    assert "--portfolio" in result.output
    assert "--exante-request-id" in result.output
