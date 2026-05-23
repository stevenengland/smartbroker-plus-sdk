"""Tests for the account-transactions CLI command."""

from io import StringIO
from typing import Any, Optional

import smartbroker_plus_sdk._cli._account_transactions_cmd as at_cmd_mod
from mockito import when
from rich.console import Console
from smartbroker_plus_sdk._cli._account_transactions_cmd import (
    _ACCOUNT_TRANSACTIONS_VIEW,
)
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._output import render_list
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from smartbroker_plus_sdk._models._account_transactions import (
    AccountTransactions,
    RestAccountTransaction,
)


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
        self, portfolio_id: str, account_id: str, **kwargs: Any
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
    assert "--portfolio" in result.output


def test_account_transactions_list_help_advertises_portfolio_env_var(
    runner: Any,
) -> None:
    result = runner.invoke(app, ["account-transactions", "list", "--help"])
    assert result.exit_code == 0
    assert "SMARTBROKER_PORTFOLIO" in result.output


def test_account_transactions_list_rejects_legacy_portfolio_id_flag(
    runner: Any,
) -> None:
    txns = _make_transactions()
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

    assert result.exit_code != 0


def test_account_transactions_list_help_cites_model_source(runner: Any) -> None:
    result = runner.invoke(app, ["account-transactions", "list", "--help"])
    assert result.exit_code == 0
    assert "Portfolio.accounts[].accountId" in result.output


def test_account_transactions_list_renders_transaction_id(runner: Any) -> None:
    txns = _make_transactions(transaction_id="txn-abc")
    when(at_cmd_mod).make_client(...).thenReturn(_FakeClient(txns))

    result = runner.invoke(
        app,
        [
            "account-transactions",
            "list",
            "DE0012345678",
            "--portfolio",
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
            "--portfolio",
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
            "--portfolio",
            "8904485001",
        ],
    )

    assert result.exit_code == 0
    assert "txn-001" in result.output


def test_prompt_if_missing_returns_tty_input() -> None:
    import sys
    import typer as typer_mod

    from smartbroker_plus_sdk._cli._prompts import prompt_if_missing

    when(sys.stdin).isatty().thenReturn(True)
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
            "--portfolio",
            "8904485001",
        ],
    )

    assert result.exit_code == 0


def _make_account_transaction_wide() -> RestAccountTransaction:
    return RestAccountTransaction.model_validate(
        {
            "transactionId": "txn-wide-001",
            "counterPartyName": "Some Bank GmbH",
            "bookingText": "Monthly fee",
            "accountNumber": "DE0099999999",
        }
    )


def _wide_account_transactions_output() -> str:
    import smartbroker_plus_sdk._cli._output as _output_mod

    buf = StringIO()
    orig = _output_mod._console
    _output_mod._console = Console(file=buf, width=300, no_color=True)
    try:
        cli_ctx = CliContext(output_format=OutputFormat.WIDE)
        render_list(
            cli_ctx,
            [_make_account_transaction_wide()],
            total=1,
            view=_ACCOUNT_TRANSACTIONS_VIEW,
        )
        return buf.getvalue()
    finally:
        _output_mod._console = orig


def test_account_transactions_list_wide_new_columns() -> None:
    output = _wide_account_transactions_output()
    for header in ("Counterparty Name", "Booking Text", "Account Number"):
        assert header in output, f"Missing wide column header: {header!r}"


def test_account_transactions_renamed_standard_headers() -> None:
    output = _wide_account_transactions_output()
    for header in ("Transaction ID", "Value Date", "Booking Date", "Transaction Type"):
        assert header in output, f"Missing renamed header: {header!r}"
    for old_header in ("TransactionId", "ValueDate", "BookingDate", "TransactionType"):
        assert old_header not in output, f"Old header still present: {old_header!r}"


class _CapturingAccountTransactionsResource:
    def __init__(self, account_transactions: AccountTransactions) -> None:
        self._data = account_transactions
        self.page_size: int | None = None

    def get_account_transactions(
        self, _portfolio_id: str, account_id: str, *, filters: Any
    ) -> AccountTransactions:
        self.page_size = filters.paging.page_size
        return self._data


class _CapturingClient:
    def __init__(self, account_transactions: AccountTransactions) -> None:
        self.account_transactions = _CapturingAccountTransactionsResource(
            account_transactions
        )


class _PortfolioCapturingAccountTransactionsResource:
    def __init__(self, account_transactions: AccountTransactions) -> None:
        self._data = account_transactions
        self.portfolio_id: str | None = None

    def get_account_transactions(
        self, portfolio_id: str, account_id: str, *, filters: Any
    ) -> AccountTransactions:
        self.portfolio_id = portfolio_id
        return self._data


class _PortfolioCapturingClient:
    def __init__(self, account_transactions: AccountTransactions) -> None:
        self.account_transactions = _PortfolioCapturingAccountTransactionsResource(
            account_transactions
        )


class TestAccountTransactionsPortfolioEnvSupport:
    def test_env_supplies_portfolio_when_flag_absent(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "P-ENV")
        client = _PortfolioCapturingClient(_make_transactions())
        when(at_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(app, ["account-transactions", "list", "DE0012345678"])

        assert result.exit_code == 0, result.output + result.stderr
        assert client.account_transactions.portfolio_id == "P-ENV"

    def test_explicit_flag_overrides_env(self, runner: Any, monkeypatch: Any) -> None:
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "P-ENV")
        client = _PortfolioCapturingClient(_make_transactions())
        when(at_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(
            app,
            [
                "account-transactions",
                "list",
                "DE0012345678",
                "--portfolio",
                "P-FLAG",
            ],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert client.account_transactions.portfolio_id == "P-FLAG"


class TestAccountTransactionsPageSizeEnvSupport:

    def test_env_supplies_page_size_when_flag_absent(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_PAGE_SIZE", "9")
        client = _CapturingClient(_make_transactions())
        when(at_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(
            app,
            [
                "account-transactions",
                "list",
                "DE0012345678",
                "--portfolio",
                "8904485001",
            ],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert client.account_transactions.page_size == 9

    def test_explicit_flag_overrides_env(self, runner: Any, monkeypatch: Any) -> None:
        monkeypatch.setenv("SMARTBROKER_PAGE_SIZE", "9")
        client = _CapturingClient(_make_transactions())
        when(at_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(
            app,
            [
                "account-transactions",
                "list",
                "DE0012345678",
                "--portfolio",
                "8904485001",
                "--page-size",
                "4",
            ],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert client.account_transactions.page_size == 4
