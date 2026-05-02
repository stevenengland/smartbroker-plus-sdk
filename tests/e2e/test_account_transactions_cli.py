"""CLI E2E tests for the account-transactions command group.

Covers:
- ``sbplus account-transactions list <accountNumber> --portfolio-id <pid>``
  against a 200/JSON stub → exit 0 and transaction data rendered to stdout
- ``sbplus account-transactions list <accountNumber>`` with ``--portfolio-id``
  omitted in non-TTY → non-zero exit via ``prompt_if_missing``
- ``sbplus account-transactions list <accountNumber> --portfolio-id <pid>``
  against a 500 stub → non-zero exit via ``@cli_error_handler``
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable

import httpx
import pytest

CliRunner = Callable[..., subprocess.CompletedProcess[str]]

_PORTFOLIO_ID = "8904485001"
_ACCOUNT_NUMBER = "DE0012345678"
_TRANSACTION_ID = "txn-acct-001"
_AMOUNT = "150.00"
_VALUE_DATE = "2024-03-01"
_BOOKING_DATE = "2024-03-02"
_TRANSACTION_TYPE = "CREDITENTRY"


def _stub_account_transactions_ok(base_url: str) -> None:
    mapping = {
        "request": {
            "method": "GET",
            "urlPath": (
                f"/b2b/api/v1/portfolios/{_PORTFOLIO_ID}"
                f"/accounttransactions/{_ACCOUNT_NUMBER}"
            ),
        },
        "response": {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {
                "accountTransactionList": [
                    {
                        "transactionId": _TRANSACTION_ID,
                        "accountNumber": _ACCOUNT_NUMBER,
                        "valueDate": _VALUE_DATE,
                        "bookingDate": _BOOKING_DATE,
                        "transactionType": _TRANSACTION_TYPE,
                        "currencyShortCode": "EUR",
                        "amount": _AMOUNT,
                    }
                ],
                "totalRows": 1,
            },
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


def _stub_account_transactions_server_error(base_url: str) -> None:
    mapping = {
        "request": {
            "method": "GET",
            "urlPath": (
                f"/b2b/api/v1/portfolios/{_PORTFOLIO_ID}"
                f"/accounttransactions/{_ACCOUNT_NUMBER}"
            ),
        },
        "response": {
            "status": 500,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {"title": "boom", "status": 500, "detail": "boom"},
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


@pytest.mark.e2e
def test_account_transactions_list_ok(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """``sbplus account-transactions list <acct> --portfolio-id <pid>`` renders transactions."""
    _stub_account_transactions_ok(seeded_wiremock)
    result = cli_runner(
        "account-transactions", "list", _ACCOUNT_NUMBER, "--portfolio-id", _PORTFOLIO_ID
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert _TRANSACTION_ID in result.stdout
    assert _AMOUNT in result.stdout


@pytest.mark.e2e
def test_account_transactions_list_missing_portfolio_id_exits_nonzero(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """Omitting --portfolio-id in non-TTY context exits non-zero via prompt_if_missing."""
    _stub_account_transactions_ok(seeded_wiremock)
    result = cli_runner("account-transactions", "list", _ACCOUNT_NUMBER)
    assert result.returncode != 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"


@pytest.mark.e2e
def test_account_transactions_list_server_error_exits_nonzero(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """SDK ServerError surfaces via cli_error_handler with a non-zero exit."""
    _stub_account_transactions_server_error(seeded_wiremock)
    result = cli_runner(
        "account-transactions", "list", _ACCOUNT_NUMBER, "--portfolio-id", _PORTFOLIO_ID
    )
    assert result.returncode != 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
