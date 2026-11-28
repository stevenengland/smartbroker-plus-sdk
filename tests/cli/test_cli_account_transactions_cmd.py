"""Tests for the account-transactions CLI command."""

import json
from typing import Optional

import httpx
import pytest

from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._v1_deprecation import (
    v1_deprecation_muted,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)
from tests.cli._helptext import (
    unwrapped,
)

_PORTFOLIO = "8904485001"
_ACCOUNT = "DE0012345678"  # pragma: allowlist secret
_V1_PATH = f"{B2B}/portfolios/{{portfolio}}/accounttransactions/{{account}}"
_V2_PATH = "/b2b/api/v2/portfolios/{portfolio}/account/{account}/transactions"
_PAGING_KEYS = frozenset({"pageOffset", "pageSize"})
_USAGE_EXIT = 2


def _v1_row(
    transaction_id: str = "txn-001",
    amount: str = "100.00",
) -> dict[str, object]:
    return {
        "transactionId": transaction_id,
        "accountNumber": _ACCOUNT,
        "valueDate": "2024-01-01",
        "bookingDate": "2024-01-02",
        "transactionType": "CREDITENTRY",
        "currencyShortCode": "EUR",
        "amount": amount,
    }


def _v1_body(
    *rows: dict[str, object], total_rows: Optional[int] = 1
) -> dict[str, object]:
    return {
        "accountTransactionList": list(rows) or [_v1_row()],
        "totalRows": total_rows,
    }


def _v2_row() -> dict[str, object]:
    return {
        "internalTransactionId": "1868042",
        "valueDate": "2026-04-28",
        "bookingDate": "2026-04-28",
        "transactionType": "SEPACREDITENTRY",
        "transactionState": "CONFIRMED",
        "amount": 1500.0,
        "cancellable": False,
        "accountDetails": {
            "accountCurrency": "EUR",
            "accountNumber": _ACCOUNT,
        },
        "securityDetails": {
            "isin": "DE0005557508",
            "displayName": "Deutsche Telekom AG",
            "instrumentType": "SHARE",
        },
    }


def _v2_body(*rows: dict[str, object]) -> dict[str, object]:
    return {"accountTransactionList": list(rows) or [_v2_row()], "totalRows": 669}


@pytest.fixture()
def both(serve: FakeBroker) -> FakeBroker:
    """Both endpoints answered, so a test can tell which one the command reached."""
    serve.on("GET", _V1_PATH, json=_v1_body())
    serve.on("GET", _V2_PATH, json=_v2_body())
    return serve


def _versions_called(broker: FakeBroker) -> list[str]:
    called = []
    for request in broker.api_requests():
        called.append("v2" if request.url.path.startswith("/b2b/api/v2/") else "v1")
    return called


def _only_request(broker: FakeBroker) -> httpx.Request:
    requests = broker.api_requests()
    assert len(requests) == 1, [str(request.url) for request in requests]
    return requests[0]


def _query(broker: FakeBroker) -> dict[str, str]:
    return dict(_only_request(broker).url.params)


def _list(
    sbplus: Sbplus,
    *extra: str,
    output: Optional[str] = None,
    env: Optional[dict[str, str]] = None,
    portfolio: Optional[str] = _PORTFOLIO,
) -> CliResult:
    argv = [
        *(("-o", output) if output else ()),
        "account-transactions",
        "list",
        _ACCOUNT,
        *(("--portfolio", portfolio) if portfolio else ()),
        *extra,
    ]
    with v1_deprecation_muted():
        return sbplus(*argv, env=env)


def test_account_transactions_help(sbplus: Sbplus) -> None:
    result = sbplus("account-transactions", "--help")
    assert result.exit_code == 0
    assert "list" in result.output


def test_account_transactions_list_subcommand_exists(sbplus: Sbplus) -> None:
    result = sbplus("account-transactions", "list", "--help")
    assert result.exit_code == 0
    assert "--portfolio" in result.output


def test_account_transactions_list_help_advertises_portfolio_env_var(
    sbplus: Sbplus,
) -> None:
    result = sbplus("account-transactions", "list", "--help")
    assert result.exit_code == 0
    assert "SMARTBROKER_PORTFOLIO" in result.output


def test_account_transactions_list_rejects_legacy_portfolio_id_flag(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    result = _list(sbplus, "--portfolio-id", _PORTFOLIO, portfolio=None)

    assert result.exit_code == _USAGE_EXIT
    assert serve.requests == []


def test_account_transactions_list_help_cites_model_source(sbplus: Sbplus) -> None:
    result = sbplus("account-transactions", "list", "--help")
    assert result.exit_code == 0
    assert "Portfolio.accounts[].account_id" in unwrapped(result.output)


def test_account_transactions_list_renders_transaction_id(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.on("GET", _V1_PATH, json=_v1_body(_v1_row(transaction_id="txn-abc")))

    result = _list(sbplus, output="table")

    assert result.exit_code == 0, result.output
    assert "txn-abc" in result.stdout


def test_account_transactions_list_renders_amount(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.on("GET", _V1_PATH, json=_v1_body(_v1_row(amount="250.50")))

    result = _list(sbplus, output="table")

    assert result.exit_code == 0, result.output
    assert "250.50" in result.stdout


def test_account_transactions_list_missing_portfolio_id_non_tty_exits_nonzero(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    result = _list(sbplus, portfolio=None)

    assert result.exit_code == _USAGE_EXIT
    assert "--portfolio" in result.output
    assert serve.requests == []


def test_account_transactions_list_total_rows_none_uses_list_length(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.on(
        "GET",
        _V1_PATH,
        json=_v1_body(
            {"transactionId": "txn-001", "amount": "10.00"},
            {"transactionId": "txn-002", "amount": "20.00"},
            total_rows=None,
        ),
    )

    result = _list(sbplus, output="table")

    assert result.exit_code == 0, result.output
    assert "txn-001" in result.stdout
    assert "txn-002" in result.stdout


def test_account_transactions_list_none_fields_render_empty(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.on("GET", _V1_PATH, json=_v1_body({}, total_rows=1))

    result = _list(sbplus, output="table")

    assert result.exit_code == 0, result.output
    assert "None" not in result.stdout


def _wide_account_transactions_output(sbplus: Sbplus, serve: FakeBroker) -> str:
    serve.on(
        "GET",
        _V1_PATH,
        json=_v1_body(
            {
                "transactionId": "txn-wide-001",
                "counterPartyName": "Some Bank GmbH",
                "bookingText": "Monthly fee",
                "accountNumber": "DE0099999999",
            }
        ),
    )
    result = _list(sbplus, output="wide")
    assert result.exit_code == 0, result.output
    return result.stdout


def test_account_transactions_list_wide_new_columns(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    output = _wide_account_transactions_output(sbplus, serve)
    for header in ("Counterparty Name", "Booking Text", "Account Number"):
        assert header in output, f"Missing wide column header: {header!r}"


def test_account_transactions_renamed_standard_headers(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    output = _wide_account_transactions_output(sbplus, serve)
    for header in ("Transaction ID", "Value Date", "Booking Date", "Transaction Type"):
        assert header in output, f"Missing renamed header: {header!r}"
    for old_header in ("TransactionId", "ValueDate", "BookingDate", "TransactionType"):
        assert old_header not in output, f"Old header still present: {old_header!r}"


class TestAccountTransactionsPortfolioEnvSupport:
    def test_env_supplies_portfolio_when_flag_absent(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        result = _list(sbplus, portfolio=None, env={"SMARTBROKER_PORTFOLIO": "P-ENV"})

        assert result.exit_code == 0, result.output
        assert _only_request(both).url.path == (
            f"{B2B}/portfolios/P-ENV/accounttransactions/{_ACCOUNT}"
        )

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        result = _list(
            sbplus, portfolio="P-FLAG", env={"SMARTBROKER_PORTFOLIO": "P-ENV"}
        )

        assert result.exit_code == 0, result.output
        assert _only_request(both).url.path == (
            f"{B2B}/portfolios/P-FLAG/accounttransactions/{_ACCOUNT}"
        )


class TestAccountTransactionsPageSizeEnvSupport:

    def test_env_supplies_page_size_when_flag_absent(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        result = _list(sbplus, env={"SMARTBROKER_PAGE_SIZE": "9"})

        assert result.exit_code == 0, result.output
        assert _query(both)["pageSize"] == "9"

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        result = _list(sbplus, "--page-size", "4", env={"SMARTBROKER_PAGE_SIZE": "9"})

        assert result.exit_code == 0, result.output
        assert _query(both)["pageSize"] == "4"


class TestAccountTransactionsApiVersionSelector:
    """V1 stays the default; V2 is reachable only when asked for by name."""

    def test_the_default_invocation_still_reaches_v1(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        result = _list(sbplus)

        assert result.exit_code == 0, result.output
        assert _versions_called(both) == ["v1"]

    def test_the_default_json_shape_is_unchanged(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        """Automation reads this; changing it by default would be breaking."""
        result = _list(sbplus, output="json")

        assert result.exit_code == 0, result.output
        assert json.loads(result.stdout) == [
            {
                "transactionId": "txn-001",
                "accountNumber": _ACCOUNT,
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

    def test_the_v2_selector_reaches_the_v2_method(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        result = _list(sbplus, "--api-version", "v2")

        assert result.exit_code == 0, result.output
        assert _versions_called(both) == ["v2"]

    def test_the_v2_selector_passes_the_account_number_through(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        _list(sbplus, "--api-version", "v2")

        assert _only_request(both).url.path == (
            f"/b2b/api/v2/portfolios/{_PORTFOLIO}/account/{_ACCOUNT}/transactions"
        )

    def test_the_v2_selector_carries_the_paging_flags(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        _list(sbplus, "--api-version", "v2", "--page-size", "5")

        assert _query(both)["pageSize"] == "5"

    def test_spelling_v1_explicitly_is_the_same_as_the_default(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        result = _list(sbplus, "--api-version", "v1")

        assert result.exit_code == 0, result.output
        assert _versions_called(both) == ["v1"]

    def test_an_unknown_version_is_rejected(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        result = _list(sbplus, "--api-version", "v3")

        assert result.exit_code == _USAGE_EXIT
        assert _versions_called(both) == []

    def test_the_v2_rows_render_their_own_columns(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        result = _list(sbplus, "--api-version", "v2", output="table")

        assert "1868042" in result.stdout
        assert "CONFIRMED" in result.stdout

    def test_the_v2_json_output_carries_the_nested_blocks(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        result = _list(sbplus, "--api-version", "v2", output="json")

        assert result.exit_code == 0, result.output
        rendered = json.loads(result.stdout)
        assert rendered[0]["internalTransactionId"] == "1868042"
        assert rendered[0]["securityDetails"]["isin"] == "DE0005557508"
        assert rendered[0]["transactionState"] == "CONFIRMED"

    def test_the_help_names_both_versions(self, sbplus: Sbplus) -> None:
        result = sbplus("account-transactions", "list", "--help")

        assert result.exit_code == 0
        assert "--api-version" in result.output


class TestAccountTransactionsV2FilterOptions:
    """The confirmed V2 filters reach the request, and only in V2 mode."""

    def test_the_date_window_reaches_the_v2_filters(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        result = _list(
            sbplus,
            "--api-version",
            "v2",
            "--from",
            "2026-08-01",
            "--to",
            "2026-08-13",
        )

        assert result.exit_code == 0, result.output
        query = _query(both)
        assert query["dateFrom"] == "2026-08-01"
        assert query["dateTo"] == "2026-08-13"

    def test_the_date_mode_reaches_the_v2_filters(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        result = _list(sbplus, "--api-version", "v2", "--date-mode", "VALUE_DATE")

        assert result.exit_code == 0, result.output
        assert _query(both)["dateMode"] == "VALUE_DATE"

    def test_executed_transactions_can_be_excluded(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        """The negated flag must survive as ``false``, not collapse to unset."""
        result = _list(sbplus, "--api-version", "v2", "--no-executed")

        assert result.exit_code == 0, result.output
        assert _query(both)["showExecutedTransactions"] == "false"

    def test_executed_transactions_can_be_asked_for_explicitly(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        _list(sbplus, "--api-version", "v2", "--executed")

        assert _query(both)["showExecutedTransactions"] == "true"

    def test_unasked_filters_stay_unset_so_the_server_defaults_stand(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        _list(sbplus, "--api-version", "v2")

        assert set(_query(both)) == _PAGING_KEYS

    def test_a_v2_filter_is_rejected_rather_than_ignored_under_v1(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        """V1 has no such parameter; accepting it would silently return unfiltered rows."""
        result = _list(sbplus, "--from", "2026-08-01")

        assert result.exit_code == _USAGE_EXIT
        assert "requires --api-version v2" in result.output
        assert _versions_called(both) == []

    def test_the_v1_invocation_is_untouched(
        self, sbplus: Sbplus, both: FakeBroker
    ) -> None:
        result = _list(sbplus)

        assert result.exit_code == 0, result.output
        assert _versions_called(both) == ["v1"]
        assert set(_query(both)) == _PAGING_KEYS

    def test_the_help_names_the_v2_only_filters(self, sbplus: Sbplus) -> None:
        result = sbplus("account-transactions", "list", "--help")

        assert result.exit_code == 0
        for option in ("--from", "--to", "--date-mode", "--executed"):
            assert option in result.output, f"Missing option: {option!r}"

    def test_the_unconfirmed_open_transactions_flag_is_not_offered(
        self, sbplus: Sbplus
    ) -> None:
        """Only behaviourally confirmed parameters reach the public surface."""
        result = sbplus("account-transactions", "list", "--help")

        assert "show-open" not in result.output


def _v2_row_populated() -> dict[str, object]:
    return {
        "internalTransactionId": "1868042",
        "amount": -28.2,
        "bookingText": "Wertpapierkauf",
        "cancellable": True,
        "transactionType": "BUY",
        "transactionState": "CONFIRMED",
        "accountDetailsCounterParty": {"customerName": "Some Bank GmbH"},
        "securityDetails": {"isin": "DE0005557508"},
    }


class TestAccountTransactionsV2WideColumns:
    """The V2 view surfaces the nested blocks the standard columns leave out."""

    def _wide_v2_output(
        self, sbplus: Sbplus, serve: FakeBroker, row: dict[str, object]
    ) -> str:
        serve.on("GET", _V2_PATH, json=_v2_body(row))
        result = _list(sbplus, "--api-version", "v2", output="wide")
        assert result.exit_code == 0, result.output
        return result.stdout

    def test_the_wide_headers_are_present(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = self._wide_v2_output(sbplus, serve, _v2_row_populated())

        for header in ("Counterparty Name", "Booking Text", "ISIN", "Cancellable"):
            assert header in output, f"Missing wide column header: {header!r}"

    def test_the_nested_values_are_rendered(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = self._wide_v2_output(sbplus, serve, _v2_row_populated())

        assert "Some Bank GmbH" in output
        assert "DE0005557508" in output
        assert "-28.2" in output
        assert "True" in output

    def test_an_empty_row_renders_blanks_rather_than_none(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        """Every V2 field is optional, so the view must survive an empty record."""
        output = self._wide_v2_output(sbplus, serve, {})

        assert "None" not in output
