"""CLI E2E tests for the health command group.

Covers:
- ``sbplus health check`` against a 200/empty stub → exit 0 and a success
  indicator on stderr
- ``sbplus health check`` against a 500 stub → non-zero exit, exercising the
  ``@cli_error_handler`` propagation path for SDK errors
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable

import httpx
import pytest

CliRunner = Callable[..., subprocess.CompletedProcess[str]]


def _stub_health_ok(base_url: str) -> None:
    mapping = {
        "request": {"method": "GET", "urlPath": "/b2b/api/v1/health"},
        "response": {"status": 200},
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


def _stub_health_server_error(base_url: str) -> None:
    mapping = {
        "request": {"method": "GET", "urlPath": "/b2b/api/v1/health"},
        "response": {
            "status": 500,
            "headers": {"Content-Type": "application/json"},
            "jsonBody": {"title": "boom", "status": 500, "detail": "boom"},
        },
    }
    httpx.post(f"{base_url}/__admin/mappings", json=mapping, timeout=5.0)


@pytest.mark.e2e
def test_health_check_ok(cli_runner: CliRunner, seeded_wiremock: str) -> None:
    """``sbplus health check`` exits 0 and prints a success indicator on stderr."""
    _stub_health_ok(seeded_wiremock)
    result = cli_runner("health", "check")
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert "✓" in result.stderr


@pytest.mark.e2e
def test_health_check_server_error_exits_nonzero(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """SDK ServerError surfaces via cli_error_handler with a non-zero exit."""
    _stub_health_server_error(seeded_wiremock)
    result = cli_runner("health", "check")
    assert result.returncode != 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
