"""Tests for the modifications CLI command."""

from typing import Any

from smartbroker_plus_sdk._cli._app import app


def test_modifications_help(runner: Any) -> None:
    result = runner.invoke(app, ["modifications", "--help"])
    assert result.exit_code == 0
    for subcmd in ("properties", "history", "calculate", "modify"):
        assert subcmd in result.output


def test_modifications_properties_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["modifications", "properties", "--help"])
    assert result.exit_code == 0
    assert "PORTFOLIO_ID" in result.output
    assert "ORDER_ID" in result.output


def test_modifications_history_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["modifications", "history", "--help"])
    assert result.exit_code == 0
    assert "PORTFOLIO_ID" in result.output
    assert "ORDER_ID" in result.output


def test_modifications_calculate_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["modifications", "calculate", "--help"])
    assert result.exit_code == 0
    assert "--payload" in result.output


def test_modifications_modify_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["modifications", "modify", "--help"])
    assert result.exit_code == 0
    assert "--payload" in result.output
    assert "2FA" in result.output
