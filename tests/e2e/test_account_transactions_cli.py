"""CLI E2E tests for the account-transactions command group.

Covers:
- ``sbplus account-transactions list <accountNumber> --portfolio <pid>``
  against a 200/JSON stub → exit 0 and transaction data rendered to stdout
- ``sbplus account-transactions list <accountNumber>`` with ``--portfolio``
  omitted in non-TTY → non-zero exit (missing required option)
- ``sbplus account-transactions list <accountNumber> --portfolio <pid>``
  against a 500 stub → non-zero exit via ``@cli_error_handler``
- the same command with ``--api-version v2`` → the V2 path, the V2 query
  string, and the V2 record rendered
- the V2 filter options → each one on the wire under its declared name, and
  every filter the caller omitted absent from the query string

The V2 stubs match on the query string as well as the path, so a command
that sent the wrong paging keys — or swagger's ignored ``sortColumns`` —
would find no mapping and fail rather than quietly pass. WireMock only
constrains the parameters a mapping names, so ``sortColumns`` is pinned
absent explicitly; without that it would be ignored rather than rejected. The
same technique pins the filter parameters absent on the unfiltered mapping, so
an SDK that sent a default the caller never asked for would find no mapping.
"""

from __future__ import annotations

import json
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
    """``sbplus account-transactions list <acct> --portfolio <pid>`` renders transactions."""
    _stub_account_transactions_ok(seeded_wiremock)
    result = cli_runner(
        "account-transactions", "list", _ACCOUNT_NUMBER, "--portfolio", _PORTFOLIO_ID
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert _TRANSACTION_ID in result.stdout
    assert _AMOUNT in result.stdout


@pytest.mark.e2e
def test_account_transactions_list_v1_warns_on_stderr_only(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """The V1 deprecation notice goes to stderr, leaving the JSON stdout parseable."""
    _stub_account_transactions_ok(seeded_wiremock)

    result = cli_runner(
        "-o",
        "json",
        "account-transactions",
        "list",
        _ACCOUNT_NUMBER,
        "--portfolio",
        _PORTFOLIO_ID,
    )

    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert "deprecated" in result.stderr.lower()
    assert json.loads(result.stdout)[0]["transactionId"] == _TRANSACTION_ID


@pytest.mark.e2e
def test_account_transactions_list_missing_portfolio_id_exits_nonzero(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """Omitting --portfolio in non-TTY context exits non-zero (missing required option)."""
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
        "account-transactions", "list", _ACCOUNT_NUMBER, "--portfolio", _PORTFOLIO_ID
    )
    assert result.returncode != 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"


_V2_PATH = (
    f"/b2b/api/v2/portfolios/{_PORTFOLIO_ID}/account/{_ACCOUNT_NUMBER}/transactions"
)
_V2_TRANSACTION_ID = "1868042"
_V2_FILTERED_TRANSACTION_ID = "1868099"
_V2_ISIN = "DE0005557508"


def _stub_account_transactions_v2_ok(base_url: str) -> None:
    mapping = {
        "request": {
            "method": "GET",
            "urlPath": _V2_PATH,
            "queryParameters": {
                "pageOffset": {"equalTo": "1"},
                "pageSize": {"equalTo": "20"},
                "sortColumns": {"absent": True},
                "dateFrom": {"absent": True},
                "dateTo": {"absent": True},
                "dateMode": {"absent": True},
                "showExecutedTransactions": {"absent": True},
                "showOpenTransactions": {"absent": True},
            },
        },
        "response": {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {
                "accountTransactionList": [
                    {
                        "internalTransactionId": _V2_TRANSACTION_ID,
                        "valueDate": _VALUE_DATE,
                        "bookingDate": _BOOKING_DATE,
                        "transactionType": _TRANSACTION_TYPE,
                        "transactionState": "CONFIRMED",
                        "amount": 1500.0,
                        "cancellable": False,
                        "accountDetails": {
                            "accountNumber": _ACCOUNT_NUMBER,
                            "accountCurrency": "EUR",
                        },
                        "securityDetails": {
                            "isin": _V2_ISIN,
                            "displayName": "Deutsche Telekom AG",
                            "instrumentType": "SHARE",
                        },
                    }
                ],
                "totalRows": 669,
            },
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


@pytest.mark.e2e
def test_account_transactions_list_v2_renders_the_v2_record(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """``--api-version v2`` hits the V2 path with the V2 query string."""
    _stub_account_transactions_v2_ok(seeded_wiremock)

    result = cli_runner(
        "account-transactions",
        "list",
        _ACCOUNT_NUMBER,
        "--portfolio",
        _PORTFOLIO_ID,
        "--api-version",
        "v2",
    )

    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert _V2_TRANSACTION_ID in result.stdout
    assert "CONFIRMED" in result.stdout


@pytest.mark.e2e
def test_account_transactions_list_v2_json_carries_the_nested_blocks(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """The nested V2 blocks survive to the automation-facing JSON output."""
    _stub_account_transactions_v2_ok(seeded_wiremock)

    result = cli_runner(
        "-o",
        "json",
        "account-transactions",
        "list",
        _ACCOUNT_NUMBER,
        "--portfolio",
        _PORTFOLIO_ID,
        "--api-version",
        "v2",
    )

    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    rendered = json.loads(result.stdout)
    assert rendered[0]["internalTransactionId"] == _V2_TRANSACTION_ID
    assert rendered[0]["securityDetails"]["isin"] == _V2_ISIN


@pytest.mark.e2e
def test_account_transactions_list_defaults_to_v1_when_only_v2_is_stubbed(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """The default must not drift to V2: with only V2 stubbed, the default fails."""
    _stub_account_transactions_v2_ok(seeded_wiremock)

    result = cli_runner(
        "account-transactions", "list", _ACCOUNT_NUMBER, "--portfolio", _PORTFOLIO_ID
    )

    assert result.returncode != 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert _V2_TRANSACTION_ID not in result.stdout


def _stub_account_transactions_v2_filtered(base_url: str) -> None:
    """Answer only the fully-filtered query, so a dropped parameter 404s."""
    mapping = {
        "request": {
            "method": "GET",
            "urlPath": _V2_PATH,
            "queryParameters": {
                "pageOffset": {"equalTo": "1"},
                "pageSize": {"equalTo": "20"},
                "dateFrom": {"equalTo": "2026-08-01"},
                "dateTo": {"equalTo": "2026-08-13"},
                "dateMode": {"equalTo": "VALUE_DATE"},
                "showExecutedTransactions": {"equalTo": "false"},
                "showOpenTransactions": {"absent": True},
            },
        },
        "response": {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {
                "accountTransactionList": [
                    {
                        "internalTransactionId": _V2_FILTERED_TRANSACTION_ID,
                        "valueDate": _VALUE_DATE,
                        "bookingDate": _BOOKING_DATE,
                        "transactionType": _TRANSACTION_TYPE,
                        "transactionState": "CONFIRMED",
                        "amount": 42.0,
                    }
                ],
                "totalRows": 1,
            },
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


@pytest.mark.e2e
def test_account_transactions_list_v2_filters_reach_the_query_string(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """Every filter option must arrive on the wire, spelled as the API declares it."""
    _stub_account_transactions_v2_filtered(seeded_wiremock)

    result = cli_runner(
        "account-transactions",
        "list",
        _ACCOUNT_NUMBER,
        "--portfolio",
        _PORTFOLIO_ID,
        "--api-version",
        "v2",
        "--from",
        "2026-08-01",
        "--to",
        "2026-08-13",
        "--date-mode",
        "VALUE_DATE",
        "--no-executed",
    )

    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert _V2_FILTERED_TRANSACTION_ID in result.stdout


@pytest.mark.e2e
def test_account_transactions_list_v2_omits_the_filters_it_was_not_given(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """The unfiltered stub pins every filter key absent, so a stray default 404s."""
    _stub_account_transactions_v2_ok(seeded_wiremock)

    result = cli_runner(
        "account-transactions",
        "list",
        _ACCOUNT_NUMBER,
        "--portfolio",
        _PORTFOLIO_ID,
        "--api-version",
        "v2",
    )

    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert _V2_TRANSACTION_ID in result.stdout


@pytest.mark.e2e
def test_account_transactions_list_rejects_a_v2_filter_under_v1(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """V1 has no date window; accepting the option would return unfiltered rows."""
    _stub_account_transactions_ok(seeded_wiremock)

    result = cli_runner(
        "account-transactions",
        "list",
        _ACCOUNT_NUMBER,
        "--portfolio",
        _PORTFOLIO_ID,
        "--from",
        "2026-08-01",
    )

    assert result.returncode != 0
    assert _TRANSACTION_ID not in result.stdout


@pytest.mark.e2e
def test_account_transactions_list_v1_and_v2_coexist(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """Both versions answer from the same run; neither shadows the other."""
    _stub_account_transactions_ok(seeded_wiremock)
    _stub_account_transactions_v2_ok(seeded_wiremock)

    v1_result = cli_runner(
        "account-transactions", "list", _ACCOUNT_NUMBER, "--portfolio", _PORTFOLIO_ID
    )
    v2_result = cli_runner(
        "account-transactions",
        "list",
        _ACCOUNT_NUMBER,
        "--portfolio",
        _PORTFOLIO_ID,
        "--api-version",
        "v2",
    )

    assert v1_result.returncode == 0, v1_result.stderr
    assert v2_result.returncode == 0, v2_result.stderr
    assert _TRANSACTION_ID in v1_result.stdout
    assert _V2_TRANSACTION_ID in v2_result.stdout
    assert _V2_TRANSACTION_ID not in v1_result.stdout
