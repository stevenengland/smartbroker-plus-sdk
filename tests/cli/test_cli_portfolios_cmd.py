"""Tests for the portfolios CLI command."""

from typing import Any

from smartbroker_plus_sdk._cli._app import app


def test_portfolios_help(runner: Any) -> None:
    result = runner.invoke(app, ["portfolios", "--help"])
    assert result.exit_code == 0
    assert "list" in result.output
    assert "get" in result.output


def test_portfolios_list_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["portfolios", "list", "--help"])
    assert result.exit_code == 0
    assert "List all portfolios" in result.output


def test_portfolios_get_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["portfolios", "get", "--help"])
    assert result.exit_code == 0
    assert "PORTFOLIO_ID" in result.output
