"""Tests for the account-transactions CLI command."""

from typing import Any, Optional

import pytest
import smartbroker_plus_sdk._cli._account_transactions_cmd as at_cmd_mod
from mockito import when
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._models._account_transactions import AccountTransactions


def _make_transactions(
    transaction_id: str = "txn-001",
    amount: str = "100.00",
    value_date: str = "2024-01-01",
    booking_date: str = "2024-01-02",
    transaction_type: str = "CREDITENTRY",
    total_rows: Optional[int] = 1,
) -> AccountTransactions:
    return AccountTransactions.model_validate(
        {
            "accountTransactionList": [
                {
                    "transactionId": transaction_id,
                    "accountNumber": "DE0012345678",
                    "valueDate": value_date,
                    "bookingDate": booking_date,
                    "transactionType": transaction_type,
                    "currencyShortCode": "EUR",
                    "amount": amount,
                }
            ],
            "totalRows": total_rows,
        }
    )


class _FakeAccountTransactionsResource:
    def __init__(self, account_transactions: AccountTransactions) -> None:
        self._data = account_transactions

    def get_account_transactions(
        self, portfolio_id: str, account_number: str, **kwargs: Any
    ) -> AccountTransactions:
        return self._data


class _FakeClient:
    def __init__(self, account_transactions: AccountTransactions) -> None:
        self.account_transactions = _FakeAccountTransactionsResource(
            account_transactions
        )


def test_account_transactions_help(runner: Any) -> None:
    result = runner.invoke(app, ["account-transactions", "--help"])
    assert result.exit_code == 0
    assert "list" in result.output


def test_account_transactions_list_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["account-transactions", "list", "--help"])
    assert result.exit_code == 0
    assert "--portfolio-id" in result.output


def test_account_transactions_list_renders_transaction_id(runner: Any) -> None:
    txns = _make_transactions(transaction_id="txn-abc")
    when(at_cmd_mod).make_client(...).thenReturn(_FakeClient(txns))

    result = runner.invoke(
        app,
        [
            "account-transactions",
            "list",
            "DE0012345678",
            "--portfolio-id",
            "8904485001",
        ],
    )

    assert result.exit_code == 0
    assert "txn-abc" in result.output


def test_account_transactions_list_renders_amount(runner: Any) -> None:
    txns = _make_transactions(amount="250.50")
    when(at_cmd_mod).make_client(...).thenReturn(_FakeClient(txns))

    result = runner.invoke(
        app,
        [
            "account-transactions",
            "list",
            "DE0012345678",
            "--portfolio-id",
            "8904485001",
        ],
    )

    assert result.exit_code == 0
    assert "250.50" in result.output


def test_account_transactions_list_missing_portfolio_id_non_tty_exits_nonzero(
    runner: Any,
) -> None:
    txns = _make_transactions()
    when(at_cmd_mod).make_client(...).thenReturn(_FakeClient(txns))

    result = runner.invoke(app, ["account-transactions", "list", "DE0012345678"])

    assert result.exit_code != 0


def test_account_transactions_list_total_rows_none_uses_list_length(
    runner: Any,
) -> None:
    txns = AccountTransactions.model_validate(
        {
            "accountTransactionList": [
                {"transactionId": "txn-001", "amount": "10.00"},
                {"transactionId": "txn-002", "amount": "20.00"},
            ],
            "totalRows": None,
        }
    )
    when(at_cmd_mod).make_client(...).thenReturn(_FakeClient(txns))

    result = runner.invoke(
        app,
        [
            "account-transactions",
            "list",
            "DE0012345678",
            "--portfolio-id",
            "8904485001",
        ],
    )

    assert result.exit_code == 0
    assert "txn-001" in result.output


def test_prompt_if_missing_returns_tty_input(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    import typer as typer_mod

    from smartbroker_plus_sdk._cli._prompts import prompt_if_missing

    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    when(typer_mod).prompt("Portfolio ID", hide_input=False).thenReturn("pid-tty")

    assert prompt_if_missing(None, "Portfolio ID") == "pid-tty"


def test_account_transactions_list_none_fields_render_empty(runner: Any) -> None:
    txns = AccountTransactions.model_validate(
        {
            "accountTransactionList": [{}],
            "totalRows": 1,
        }
    )
    when(at_cmd_mod).make_client(...).thenReturn(_FakeClient(txns))

    result = runner.invoke(
        app,
        [
            "account-transactions",
            "list",
            "DE0012345678",
            "--portfolio-id",
            "8904485001",
        ],
    )

    assert result.exit_code == 0
