"""Tests for the transactions CLI command."""

from io import StringIO
from typing import Any

import smartbroker_plus_sdk._cli._transactions_cmd as txn_cmd_mod
from mockito import when
from rich.console import Console
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._output import render_list
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from smartbroker_plus_sdk._cli._transactions_cmd import TRANSACTION_VIEW
from smartbroker_plus_sdk import Transaction
from tests.cli._help_assertions import (  # private-import-allow: test-suite-internal helper
    assert_help_documents,
)


def test_transactions_help(runner: Any) -> None:
    result = runner.invoke(app, ["transactions", "--help"])
    assert result.exit_code == 0
    assert "list-pending" in result.output
    assert "status" in result.output


def test_transactions_list_pending_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["transactions", "list-pending", "--help"])
    assert result.exit_code == 0
    assert "List pending TAN transactions" in result.output


def test_transactions_status_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["transactions", "status", "--help"])
    assert result.exit_code == 0
    assert_help_documents(result.output, "TRANSACTION_ID")


def _make_transaction_with_tan(tan: str = "999888") -> Transaction:
    return Transaction.model_validate(
        {
            "id": "txn-001",
            "profileId": "prof-001",
            "correlationId": "corr-001",
            "title": "Order TAN",
            "calculatedTan": tan,
            "details": [],
            "status": "PENDING",
            "mode": "SIGNATURE",
            "createdAt": "2024-01-01T12:00:00Z",
        }
    )


class _FakeTransactionsResource:
    def __init__(self, txns: list[Transaction]) -> None:
        self._data = txns

    def list_pending(self) -> list[Transaction]:
        return self._data


class _FakeClient:
    def __init__(self, txns: list[Transaction]) -> None:
        self.transactions = _FakeTransactionsResource(txns)


def test_transactions_list_pending_no_tan_in_table_output(runner: Any) -> None:
    tan_value = "999888"
    txn = _make_transaction_with_tan(tan=tan_value)
    when(txn_cmd_mod).make_client(...).thenReturn(_FakeClient([txn]))

    result = runner.invoke(app, ["--output", "table", "transactions", "list-pending"])

    assert result.exit_code == 0
    assert tan_value not in result.output


def test_transactions_list_pending_no_tan_in_wide_output(runner: Any) -> None:
    tan_value = "999888"
    txn = _make_transaction_with_tan(tan=tan_value)
    when(txn_cmd_mod).make_client(...).thenReturn(_FakeClient([txn]))

    result = runner.invoke(app, ["--output", "wide", "transactions", "list-pending"])

    assert result.exit_code == 0
    assert tan_value not in result.output


def _wide_transactions_output() -> str:
    import smartbroker_plus_sdk._cli._output as _output_mod

    buf = StringIO()
    orig = _output_mod._console
    _output_mod._console = Console(
        file=buf, width=300, no_color=True, force_terminal=False, legacy_windows=False
    )
    try:
        cli_ctx = CliContext(output_format=OutputFormat.WIDE)
        render_list(
            cli_ctx,
            [_make_transaction_with_tan()],
            total=1,
            view=TRANSACTION_VIEW,
        )
        return buf.getvalue()
    finally:
        _output_mod._console = orig


def test_transactions_renamed_wide_headers() -> None:
    output = _wide_transactions_output()
    assert "Profile ID" in output, "Missing renamed header: 'Profile ID'"
    assert "Correlation ID" in output, "Missing renamed header: 'Correlation ID'"
    assert "ProfileID" not in output, "Old header 'ProfileID' still present"
    assert "CorrelationID" not in output, "Old header 'CorrelationID' still present"
