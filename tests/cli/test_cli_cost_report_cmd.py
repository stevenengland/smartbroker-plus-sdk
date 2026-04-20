"""Tests for the cost report CLI command."""

from typing import Any

from smartbroker_plus_api._cli._app import app


def test_cost_report_help(runner: Any) -> None:
    result = runner.invoke(app, ["cost-report", "--help"])
    assert result.exit_code == 0
    assert "estimate" in result.output


def test_cost_report_estimate_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["cost-report", "estimate", "--help"])
    assert result.exit_code == 0
    assert "--portfolio" in result.output
    assert "--exante-request-id" in result.output
