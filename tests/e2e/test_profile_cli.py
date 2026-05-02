"""CLI E2E tests for the profile command group.

Covers:
- ``sbplus profile account-numbers`` against a 200/JSON stub → exit 0 and
  the three account-number values rendered to stdout
- ``sbplus profile account-numbers`` against a 500 stub → non-zero exit,
  exercising the ``@cli_error_handler`` propagation path for SDK errors
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable

import httpx
import pytest

CliRunner = Callable[..., subprocess.CompletedProcess[str]]

_ACCOUNT_NUMBER = "8904485001"
_CUSTODY_ACCOUNT_NUMBER = "8904485002"
_CUSTOMER_NUMBER = "1122334455"


def _stub_account_numbers_ok(base_url: str) -> None:
    mapping = {
        "request": {
            "method": "GET",
            "urlPath": "/b2b/api/v1/profiles/me/account-numbers",
        },
        "response": {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {
                "accountNumber": _ACCOUNT_NUMBER,
                "custodyAccountNumber": _CUSTODY_ACCOUNT_NUMBER,
                "customerNumber": _CUSTOMER_NUMBER,
            },
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


def _stub_account_numbers_server_error(base_url: str) -> None:
    mapping = {
        "request": {
            "method": "GET",
            "urlPath": "/b2b/api/v1/profiles/me/account-numbers",
        },
        "response": {
            "status": 500,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {"title": "boom", "status": 500, "detail": "boom"},
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


@pytest.mark.e2e
def test_profile_account_numbers_ok(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """``sbplus profile account-numbers`` lists the customer's account numbers."""
    _stub_account_numbers_ok(seeded_wiremock)
    result = cli_runner("profile", "account-numbers")
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert _ACCOUNT_NUMBER in result.stdout
    assert _CUSTODY_ACCOUNT_NUMBER in result.stdout
    assert _CUSTOMER_NUMBER in result.stdout


@pytest.mark.e2e
def test_profile_account_numbers_server_error_exits_nonzero(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """SDK ServerError surfaces via cli_error_handler with a non-zero exit."""
    _stub_account_numbers_server_error(seeded_wiremock)
    result = cli_runner("profile", "account-numbers")
    assert result.returncode != 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
