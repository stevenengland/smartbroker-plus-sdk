"""CLI E2E tests for the positions command group.

Covers:
- ``sbplus -o json positions list --portfolio <id>`` → exit 0 and JSON matching stub
- ``sbplus positions get <isin> --portfolio <id>`` for an unmatched ISIN → non-zero,
  not-found message naming the ISIN
- ``sbplus positions for-account <acct> --portfolio-id <pid>`` → exit 0, positions rendered
- ``sbplus positions for-account <acct>`` without ``--portfolio-id`` in non-TTY → non-zero
- ``sbplus positions for-account <acct> --portfolio-id <pid>`` against 500 stub → non-zero
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable

import httpx
import pytest

from tests.e2e._stubs import _PORTFOLIO_ID, _POSITION_ISIN, stub_positions

CliRunner = Callable[..., subprocess.CompletedProcess[str]]

_ACCOUNT_NUMBER = "DE0099999999"


def _stub_positions_for_account_ok(base_url: str) -> None:
    mapping = {
        "request": {
            "method": "GET",
            "urlPath": (
                f"/b2b/api/v1/portfolios/{_PORTFOLIO_ID}"
                f"/account/{_ACCOUNT_NUMBER}/positions"
            ),
        },
        "response": {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {
                "items": [
                    {
                        "isin": _POSITION_ISIN,
                        "assetName": "NVIDIA Corp.",
                        "assetQuotation": "UNIT",
                        "instrumentType": "SHARE",
                        "custodyCountry": "DE",
                        "currency": "USD",
                        "units": 10.0,
                    }
                ],
                "size": 1,
                "total": 1,
            },
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


def _stub_positions_for_account_server_error(base_url: str) -> None:
    mapping = {
        "request": {
            "method": "GET",
            "urlPath": (
                f"/b2b/api/v1/portfolios/{_PORTFOLIO_ID}"
                f"/account/{_ACCOUNT_NUMBER}/positions"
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
def test_positions_list_json(cli_runner: CliRunner, seeded_wiremock: str) -> None:
    """``sbplus -o json positions list --portfolio <id>`` returns positions matching stub."""
    stub_positions(seeded_wiremock, _PORTFOLIO_ID)
    result = cli_runner("-o", "json", "positions", "list", "--portfolio", _PORTFOLIO_ID)
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert data[0]["isin"] == _POSITION_ISIN


@pytest.mark.e2e
def test_positions_get_unknown_isin_reports_identifier(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """``positions get`` with an unmatched ISIN exits non-zero and names the ISIN.

    Verifies the identifier-named not-found message end to end: the CLI scans
    ``iter_all`` against the real positions endpoint, finds no match, and
    raises ``NotFoundError`` carrying the queried ISIN.
    """
    stub_positions(seeded_wiremock, _PORTFOLIO_ID)
    unknown_isin = "XX0000000000"
    result = cli_runner("positions", "get", unknown_isin, "--portfolio", _PORTFOLIO_ID)
    assert result.returncode != 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert unknown_isin in result.stderr


@pytest.mark.e2e
def test_positions_for_account_ok(cli_runner: CliRunner, seeded_wiremock: str) -> None:
    """``sbplus positions for-account <acct> --portfolio-id <pid>`` renders positions."""
    _stub_positions_for_account_ok(seeded_wiremock)
    result = cli_runner(
        "positions", "for-account", _ACCOUNT_NUMBER, "--portfolio-id", _PORTFOLIO_ID
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert _POSITION_ISIN in result.stdout


@pytest.mark.e2e
def test_positions_for_account_missing_portfolio_id_exits_nonzero(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """Omitting --portfolio-id in non-TTY exits non-zero via prompt_if_missing."""
    result = cli_runner("positions", "for-account", _ACCOUNT_NUMBER)
    assert result.returncode != 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"


@pytest.mark.e2e
def test_positions_for_account_server_error_exits_nonzero(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """SDK ServerError surfaces via cli_error_handler with a non-zero exit."""
    _stub_positions_for_account_server_error(seeded_wiremock)
    result = cli_runner(
        "positions", "for-account", _ACCOUNT_NUMBER, "--portfolio-id", _PORTFOLIO_ID
    )
    assert result.returncode != 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
