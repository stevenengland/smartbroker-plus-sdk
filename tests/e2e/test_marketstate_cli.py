"""CLI E2E tests for the marketstate command group.

Covers:
- ``sbplus marketstate crypto-prices <isin>`` against a 200/JSON stub → exit 0
  and the ISIN rendered to stdout.
- ``sbplus marketstate crypto-prices <isin>`` against a 500 stub → non-zero exit,
  exercising the ``@cli_error_handler`` propagation path for SDK errors.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable

import httpx
import pytest

CliRunner = Callable[..., subprocess.CompletedProcess[str]]

_BTC_ISIN = "XC000A2YY6Q6"


def _stub_marketstate_ok(base_url: str) -> None:
    mapping = {
        "request": {
            "method": "GET",
            "urlPath": "/b2b/api/v1/marketstate",
            "queryParameters": {"isin": {"equalTo": _BTC_ISIN}},
        },
        "response": {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {
                "isin": _BTC_ISIN,
                "currency": "EUR",
                "bid": {"value": 85000.0, "quantity": 1.0},
                "ask": {"value": 85050.0, "quantity": 1.0},
            },
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


def _stub_marketstate_server_error(base_url: str) -> None:
    mapping = {
        "request": {
            "method": "GET",
            "urlPath": "/b2b/api/v1/marketstate",
        },
        "response": {
            "status": 500,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {"title": "boom", "status": 500, "detail": "boom"},
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


@pytest.mark.e2e
def test_marketstate_crypto_prices_ok(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """``sbplus marketstate crypto-prices <isin>`` renders price data on exit 0."""
    _stub_marketstate_ok(seeded_wiremock)
    result = cli_runner("marketstate", "crypto-prices", _BTC_ISIN)
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert _BTC_ISIN in result.stdout


@pytest.mark.e2e
def test_marketstate_crypto_prices_server_error_exits_nonzero(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """SDK ServerError surfaces via cli_error_handler with a non-zero exit."""
    _stub_marketstate_server_error(seeded_wiremock)
    result = cli_runner("marketstate", "crypto-prices", _BTC_ISIN)
    assert result.returncode != 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
