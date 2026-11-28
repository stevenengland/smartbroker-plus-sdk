"""The account-transactions CLI flags the deprecated V1 path without spoiling stdout."""

import json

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
    rewrapped,
    unwrapped,
)

_PORTFOLIO = "8904485001"
_ACCOUNT = "DE0012345678"  # pragma: allowlist secret
_V1_ARGS = ("account-transactions", "list", _ACCOUNT, "--portfolio", _PORTFOLIO)
_V2_ARGS = (*_V1_ARGS, "--api-version", "v2")


@pytest.fixture()
def serve(serve: FakeBroker) -> FakeBroker:
    """A logged-in sandbox credential answering both endpoint versions."""
    serve.on(
        "GET",
        f"{B2B}/portfolios/{{portfolio}}/accounttransactions/{{account}}",
        json={
            "accountTransactionList": [{"transactionId": "txn-001", "amount": "10.00"}],
            "totalRows": 1,
        },
    )
    serve.on(
        "GET",
        "/b2b/api/v2/portfolios/{portfolio}/account/{account}/transactions",
        json={
            "accountTransactionList": [{"internalTransactionId": "txn-001"}],
            "totalRows": 1,
        },
    )
    return serve


def _run(sbplus: Sbplus, *argv: str) -> CliResult:
    with v1_deprecation_muted():
        return sbplus(*argv)


def test_v1_listing_warns_on_stderr(sbplus: Sbplus, serve: FakeBroker) -> None:
    result = _run(sbplus, *_V1_ARGS)

    assert result.exit_code == 0, result.output
    assert "deprecated" in result.stderr.lower()
    assert "v2" in result.stderr.lower()
    assert "deprecated" not in result.stdout.lower()


def test_v2_listing_does_not_warn(sbplus: Sbplus, serve: FakeBroker) -> None:
    result = _run(sbplus, *_V2_ARGS)

    assert result.exit_code == 0, result.output
    assert "deprecated" not in result.stderr.lower()


def test_v1_json_output_stays_parseable(sbplus: Sbplus, serve: FakeBroker) -> None:
    result = _run(sbplus, "--output", "json", *_V1_ARGS)

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)


def test_v1_notice_announces_no_removal_release(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    result = _run(sbplus, *_V1_ARGS)

    assert result.exit_code == 0, result.output
    assert "remov" not in result.stderr.lower()


def test_list_help_names_the_account_number(sbplus: Sbplus) -> None:
    result = sbplus("account-transactions", "list", "--help")

    assert result.exit_code == 0
    assert "account number" in rewrapped(result.output).lower()


def test_list_help_names_both_identifiers_the_segment_carries(sbplus: Sbplus) -> None:
    result = sbplus("account-transactions", "list", "--help")

    helptext = unwrapped(result.output)
    assert "Portfolio.accounts[].account_id" in helptext
    assert "CustomerProfileAccountNumbers.account_number" in helptext
