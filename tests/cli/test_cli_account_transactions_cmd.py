"""Tests for the account-transactions CLI command."""

import json
from collections.abc import Sequence
from datetime import date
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
from smartbroker_plus_sdk._cli._output import ListView, render_list
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from tests.cli._helptext import (  # private-import-allow: test-suite-internal helper
    unwrapped,
)
from smartbroker_plus_sdk import (
    AccountTransactions,
    AccountTransactionsV2,
    AccountTransactionV2,
    RestAccountTransaction,
    TransactionDateMode,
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
    assert "Portfolio.accounts[].account_id" in unwrapped(result.output)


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


def _wide_output(rows: Sequence[Any], view: ListView[Any]) -> str:
    """Render ``rows`` through ``view`` in wide mode against a captured console."""
    import smartbroker_plus_sdk._cli._output as _output_mod

    buf = StringIO()
    orig = _output_mod._console
    _output_mod._console = Console(
        file=buf, width=300, no_color=True, force_terminal=False, legacy_windows=False
    )
    try:
        cli_ctx = CliContext(output_format=OutputFormat.WIDE)
        render_list(cli_ctx, rows, total=len(rows), view=view)
        return buf.getvalue()
    finally:
        _output_mod._console = orig


def _wide_account_transactions_output() -> str:
    return _wide_output([_make_account_transaction_wide()], _ACCOUNT_TRANSACTIONS_VIEW)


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


def _make_v2_transactions() -> AccountTransactionsV2:
    return AccountTransactionsV2.model_validate(
        {
            "accountTransactionList": [
                {
                    "internalTransactionId": "1868042",
                    "valueDate": "2026-04-28",
                    "bookingDate": "2026-04-28",
                    "transactionType": "SEPACREDITENTRY",
                    "transactionState": "CONFIRMED",
                    "amount": 1500.0,
                    "cancellable": False,
                    "accountDetails": {
                        "accountCurrency": "EUR",
                        "accountNumber": "DE0012345678",
                    },
                    "securityDetails": {
                        "isin": "DE0005557508",
                        "displayName": "Deutsche Telekom AG",
                        "instrumentType": "SHARE",
                    },
                }
            ],
            "totalRows": 669,
        }
    )


class _VersionCapturingResource:
    """Records which version the command reached for, and with what."""

    def __init__(self) -> None:
        self.versions_called: list[str] = []
        self.account_number: str | None = None
        self.filters: Any = None

    def get_account_transactions(
        self, portfolio_id: str, account_id: str, *, filters: Any
    ) -> AccountTransactions:
        self.versions_called.append("v1")
        self.filters = filters
        return _make_transactions()

    def get_account_transactions_v2(
        self, portfolio_id: str, account_number: str, *, filters: Any
    ) -> AccountTransactionsV2:
        self.versions_called.append("v2")
        self.account_number = account_number
        self.filters = filters
        return _make_v2_transactions()


class _VersionCapturingClient:
    def __init__(self) -> None:
        self.account_transactions = _VersionCapturingResource()


def _invoke_list(runner: Any, *extra: str, output: str | None = None) -> Any:
    return runner.invoke(
        app,
        [
            *(("-o", output) if output else ()),
            "account-transactions",
            "list",
            "DE0012345678",
            "--portfolio",
            "8904485001",
            *extra,
        ],
    )


class TestAccountTransactionsApiVersionSelector:
    """V1 stays the default; V2 is reachable only when asked for by name."""

    def test_the_default_invocation_still_reaches_v1(self, runner: Any) -> None:
        client = _VersionCapturingClient()
        when(at_cmd_mod).make_client(...).thenReturn(client)

        result = _invoke_list(runner)

        assert result.exit_code == 0, result.output + result.stderr
        assert client.account_transactions.versions_called == ["v1"]

    def test_the_default_json_shape_is_unchanged(self, runner: Any) -> None:
        """Automation reads this; changing it by default would be breaking."""
        client = _VersionCapturingClient()
        when(at_cmd_mod).make_client(...).thenReturn(client)

        result = _invoke_list(runner, output="json")

        assert result.exit_code == 0, result.output + result.stderr
        assert json.loads(result.stdout) == [
            {
                "transactionId": "txn-001",
                "accountNumber": "DE0012345678",
                "valueDate": "2024-01-01",
                "bookingDate": "2024-01-02",
                "transactionType": "CREDITENTRY",
                "currencyShortCode": "EUR",
                "amount": "100.00",
                "comment1": None,
                "comment2": None,
                "bookingText": None,
                "counterPartyAccountNumber": None,
                "counterPartyName": None,
                "referenceId": None,
            }
        ]

    def test_the_v2_selector_reaches_the_v2_method(self, runner: Any) -> None:
        client = _VersionCapturingClient()
        when(at_cmd_mod).make_client(...).thenReturn(client)

        result = _invoke_list(runner, "--api-version", "v2")

        assert result.exit_code == 0, result.output + result.stderr
        assert client.account_transactions.versions_called == ["v2"]

    def test_the_v2_selector_passes_the_account_number_through(
        self, runner: Any
    ) -> None:
        client = _VersionCapturingClient()
        when(at_cmd_mod).make_client(...).thenReturn(client)

        _invoke_list(runner, "--api-version", "v2")

        assert client.account_transactions.account_number == "DE0012345678"

    def test_the_v2_selector_carries_the_paging_flags(self, runner: Any) -> None:
        client = _VersionCapturingClient()
        when(at_cmd_mod).make_client(...).thenReturn(client)

        _invoke_list(runner, "--api-version", "v2", "--page-size", "5")

        assert client.account_transactions.filters.paging.page_size == 5

    def test_spelling_v1_explicitly_is_the_same_as_the_default(
        self, runner: Any
    ) -> None:
        client = _VersionCapturingClient()
        when(at_cmd_mod).make_client(...).thenReturn(client)

        result = _invoke_list(runner, "--api-version", "v1")

        assert result.exit_code == 0, result.output + result.stderr
        assert client.account_transactions.versions_called == ["v1"]

    def test_an_unknown_version_is_rejected(self, runner: Any) -> None:
        client = _VersionCapturingClient()
        when(at_cmd_mod).make_client(...).thenReturn(client)

        result = _invoke_list(runner, "--api-version", "v3")

        assert result.exit_code != 0
        assert client.account_transactions.versions_called == []

    def test_the_v2_rows_render_their_own_columns(self, runner: Any) -> None:
        client = _VersionCapturingClient()
        when(at_cmd_mod).make_client(...).thenReturn(client)

        result = _invoke_list(runner, "--api-version", "v2")

        assert "1868042" in result.output
        assert "CONFIRMED" in result.output

    def test_the_v2_json_output_carries_the_nested_blocks(self, runner: Any) -> None:
        client = _VersionCapturingClient()
        when(at_cmd_mod).make_client(...).thenReturn(client)

        result = _invoke_list(runner, "--api-version", "v2", output="json")

        assert result.exit_code == 0, result.output + result.stderr
        rendered = json.loads(result.stdout)
        assert rendered[0]["internalTransactionId"] == "1868042"
        assert rendered[0]["securityDetails"]["isin"] == "DE0005557508"
        assert rendered[0]["transactionState"] == "CONFIRMED"

    def test_the_help_names_both_versions(self, runner: Any) -> None:
        result = runner.invoke(app, ["account-transactions", "list", "--help"])

        assert result.exit_code == 0
        assert "--api-version" in result.output


class TestAccountTransactionsV2FilterOptions:
    """The confirmed V2 filters reach the request, and only in V2 mode."""

    def test_the_date_window_reaches_the_v2_filters(self, runner: Any) -> None:
        client = _VersionCapturingClient()
        when(at_cmd_mod).make_client(...).thenReturn(client)

        result = _invoke_list(
            runner,
            "--api-version",
            "v2",
            "--from",
            "2026-08-01",
            "--to",
            "2026-08-13",
        )

        assert result.exit_code == 0, result.output + result.stderr
        filters = client.account_transactions.filters
        assert filters.date_from == date(2026, 8, 1)
        assert filters.date_to == date(2026, 8, 13)

    def test_the_date_mode_reaches_the_v2_filters(self, runner: Any) -> None:
        client = _VersionCapturingClient()
        when(at_cmd_mod).make_client(...).thenReturn(client)

        result = _invoke_list(
            runner, "--api-version", "v2", "--date-mode", "VALUE_DATE"
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert (
            client.account_transactions.filters.date_mode
            is TransactionDateMode.VALUE_DATE
        )

    def test_executed_transactions_can_be_excluded(self, runner: Any) -> None:
        """The negated flag must survive as ``False``, not collapse to unset."""
        client = _VersionCapturingClient()
        when(at_cmd_mod).make_client(...).thenReturn(client)

        result = _invoke_list(runner, "--api-version", "v2", "--no-executed")

        assert result.exit_code == 0, result.output + result.stderr
        assert client.account_transactions.filters.show_executed_transactions is False

    def test_executed_transactions_can_be_asked_for_explicitly(
        self, runner: Any
    ) -> None:
        client = _VersionCapturingClient()
        when(at_cmd_mod).make_client(...).thenReturn(client)

        _invoke_list(runner, "--api-version", "v2", "--executed")

        assert client.account_transactions.filters.show_executed_transactions is True

    def test_unasked_filters_stay_unset_so_the_server_defaults_stand(
        self, runner: Any
    ) -> None:
        client = _VersionCapturingClient()
        when(at_cmd_mod).make_client(...).thenReturn(client)

        _invoke_list(runner, "--api-version", "v2")

        filters = client.account_transactions.filters
        assert filters.date_from is None
        assert filters.date_to is None
        assert filters.date_mode is None
        assert filters.show_executed_transactions is None

    def test_a_v2_filter_is_rejected_rather_than_ignored_under_v1(
        self, runner: Any
    ) -> None:
        """V1 has no such parameter; accepting it would silently return unfiltered rows."""
        client = _VersionCapturingClient()
        when(at_cmd_mod).make_client(...).thenReturn(client)

        result = _invoke_list(runner, "--from", "2026-08-01")

        assert result.exit_code != 0
        assert client.account_transactions.versions_called == []

    def test_the_v1_invocation_is_untouched(self, runner: Any) -> None:
        client = _VersionCapturingClient()
        when(at_cmd_mod).make_client(...).thenReturn(client)

        result = _invoke_list(runner)

        assert result.exit_code == 0, result.output + result.stderr
        assert client.account_transactions.versions_called == ["v1"]
        assert not hasattr(client.account_transactions.filters, "date_from")

    def test_the_help_names_the_v2_only_filters(self, runner: Any) -> None:
        result = runner.invoke(app, ["account-transactions", "list", "--help"])

        assert result.exit_code == 0
        for option in ("--from", "--to", "--date-mode", "--executed"):
            assert option in result.output, f"Missing option: {option!r}"

    def test_the_unconfirmed_open_transactions_flag_is_not_offered(
        self, runner: Any
    ) -> None:
        """Only behaviourally confirmed parameters reach the public surface."""
        result = runner.invoke(app, ["account-transactions", "list", "--help"])

        assert "show-open" not in result.output


def _wide_v2_output(row: AccountTransactionV2) -> str:
    return _wide_output([row], at_cmd_mod._ACCOUNT_TRANSACTIONS_V2_VIEW)


def _v2_row_populated() -> AccountTransactionV2:
    return AccountTransactionV2.model_validate(
        {
            "internalTransactionId": "1868042",
            "amount": -28.2,
            "bookingText": "Wertpapierkauf",
            "cancellable": True,
            "transactionType": "BUY",
            "transactionState": "CONFIRMED",
            "accountDetailsCounterParty": {"customerName": "Some Bank GmbH"},
            "securityDetails": {"isin": "DE0005557508"},
        }
    )


class TestAccountTransactionsV2WideColumns:
    """The V2 view surfaces the nested blocks the standard columns leave out."""

    def test_the_wide_headers_are_present(self) -> None:
        output = _wide_v2_output(_v2_row_populated())

        for header in ("Counterparty Name", "Booking Text", "ISIN", "Cancellable"):
            assert header in output, f"Missing wide column header: {header!r}"

    def test_the_nested_values_are_rendered(self) -> None:
        output = _wide_v2_output(_v2_row_populated())

        assert "Some Bank GmbH" in output
        assert "DE0005557508" in output
        assert "-28.2" in output
        assert "True" in output

    def test_an_empty_row_renders_blanks_rather_than_none(self) -> None:
        """Every V2 field is optional, so the view must survive an empty record."""
        output = _wide_v2_output(AccountTransactionV2.model_validate({}))

        assert "None" not in output
