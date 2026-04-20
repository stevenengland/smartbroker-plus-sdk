"""Tests for the transactions CLI command."""

from typer.testing import CliRunner

from smartbroker_plus_api._cli._app import app

runner = CliRunner()


def test_transactions_help() -> None:
    result = runner.invoke(app, ["transactions", "--help"])
    assert result.exit_code == 0
    assert "list-pending" in result.output
    assert "status" in result.output


def test_transactions_list_pending_subcommand_exists() -> None:
    result = runner.invoke(app, ["transactions", "list-pending", "--help"])
    assert result.exit_code == 0
    assert "List pending TAN transactions" in result.output


def test_transactions_status_subcommand_exists() -> None:
    result = runner.invoke(app, ["transactions", "status", "--help"])
    assert result.exit_code == 0
    assert "TRANSACTION_ID" in result.output
