"""The account-transactions CLI flags the deprecated V1 path without spoiling stdout."""

import json
from typing import Any

import smartbroker_plus_sdk._cli._account_transactions_cmd as at_cmd_mod
from mockito import when

from smartbroker_plus_sdk import AccountTransactions, AccountTransactionsV2
from smartbroker_plus_sdk._cli._app import app
from tests.cli._helptext import (  # private-import-allow: test-suite-internal helper
    rewrapped,
    unwrapped,
)

_PORTFOLIO = "8904485001"
_ACCOUNT = "DE0012345678"  # pragma: allowlist secret
_V1_ARGS = ["account-transactions", "list", _ACCOUNT, "--portfolio", _PORTFOLIO]
_V2_ARGS = [*_V1_ARGS, "--api-version", "v2"]


def _v1_transactions() -> AccountTransactions:
    return AccountTransactions.model_validate(
        {
            "accountTransactionList": [{"transactionId": "txn-001", "amount": "10.00"}],
            "totalRows": 1,
        }
    )


def _v2_transactions() -> AccountTransactionsV2:
    return AccountTransactionsV2.model_validate(
        {
            "accountTransactionList": [{"internalTransactionId": "txn-001"}],
            "totalRows": 1,
        }
    )


class _FakeAccountTransactionsResource:
    def get_account_transactions(
        self, portfolio_id: str, account_id: str, **kwargs: Any
    ) -> AccountTransactions:
        return _v1_transactions()

    def get_account_transactions_v2(
        self, portfolio_id: str, account_number: str, **kwargs: Any
    ) -> AccountTransactionsV2:
        return _v2_transactions()


class _FakeClient:
    def __init__(self) -> None:
        self.account_transactions = _FakeAccountTransactionsResource()


def _install_fake_client() -> None:
    when(at_cmd_mod).make_client(...).thenReturn(_FakeClient())


def test_v1_listing_warns_on_stderr(runner: Any) -> None:
    _install_fake_client()

    result = runner.invoke(app, _V1_ARGS)

    assert result.exit_code == 0
    assert "deprecated" in result.stderr.lower()
    assert "v2" in result.stderr.lower()


def test_v2_listing_does_not_warn(runner: Any) -> None:
    _install_fake_client()

    result = runner.invoke(app, _V2_ARGS)

    assert result.exit_code == 0
    assert "deprecated" not in result.stderr.lower()


def test_v1_json_output_stays_parseable(runner: Any) -> None:
    _install_fake_client()

    result = runner.invoke(app, ["--output", "json", *_V1_ARGS])

    assert result.exit_code == 0
    assert json.loads(result.stdout)


def test_v1_notice_announces_no_removal_release(runner: Any) -> None:
    _install_fake_client()

    result = runner.invoke(app, _V1_ARGS)

    assert "remov" not in result.stderr.lower()


def test_list_help_names_the_account_number(runner: Any) -> None:
    result = runner.invoke(app, ["account-transactions", "list", "--help"])

    assert result.exit_code == 0
    assert "account number" in rewrapped(result.output).lower()


def test_list_help_names_both_identifiers_the_segment_carries(runner: Any) -> None:
    result = runner.invoke(app, ["account-transactions", "list", "--help"])

    helptext = unwrapped(result.output)
    assert "Portfolio.accounts[].account_id" in helptext
    assert "CustomerProfileAccountNumbers.account_number" in helptext
