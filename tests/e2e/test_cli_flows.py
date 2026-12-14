"""CLI smoke E2E flows exercised against a WireMock testcontainer.

Covers:
- ``sbplus portfolios list --output json`` → exit 0 and JSON matching stub
- ``sbplus orders calculate`` → exit 0 and JSON containing order data
- ``sbplus portfolios list`` with an expired refresh token rejected by the
  authorization server → non-zero exit and a recognizable error surface
  (the auto-relogin retry path's non-TTY branch, the most novel runtime
  behaviour delivered by PRD old#95)
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from ._stubs import _PORTFOLIO_ID, stub_invalid_grant_on_refresh
from tests._seeding import (
    Seeder,
)
from tests._token_state import (
    EXPIRED,
)

CliRunner = Callable[..., subprocess.CompletedProcess[str]]
TEST_TOKEN = "e2e-fixture-token"
E2E_CLIENT_SECRET = "e2e-secret"  # pragma: allowlist secret


@pytest.mark.e2e
def test_portfolios_list_json(cli_runner: CliRunner) -> None:
    """``sbplus -o json portfolios list`` returns portfolio matching the stub."""
    result = cli_runner("-o", "json", "portfolios", "list")
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert isinstance(data, list)
    assert len(data) == 1
    assert data[0]["id"] == _PORTFOLIO_ID


@pytest.mark.e2e
def test_orders_calculate_json(cli_runner: CliRunner) -> None:
    """``sbplus -o json orders calculate`` returns calculation response matching the stub."""
    result = cli_runner(
        "-o",
        "json",
        "orders",
        "calculate",
        "--portfolio",
        _PORTFOLIO_ID,
        "--isin",
        "US67066G1040",
        "--exchange",
        "NAD",
        "--direction",
        "BUY",
        "--units",
        "1.0",
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert data["orderData"]["isin"] == "US67066G1040"
    assert data["orderData"]["transactionDirection"] == "BUY"


@pytest.mark.e2e
def test_portfolios_list_invalid_grant_non_tty_exits_cleanly(
    cli_runner: CliRunner,
    seeded_wiremock: str,
    tmp_path: Path,
) -> None:
    """Refresh-token expiry surfaces as a clean non-TTY auth-error exit.

    The cli_runner fixture seeds a fresh token; we overwrite it with an
    already-expired one and stub the token endpoint to reject the refresh
    with ``invalid_grant``. Running under subprocess (no TTY) the auto-
    relogin browser path is intentionally skipped, so the CLI exits with
    code 11 and renders an actionable session-expired message on stderr.
    """
    Seeder(tmp_path).custom_server(
        seeded_wiremock,
        base_url=seeded_wiremock,
        alias="wiremock",
        client_secret=E2E_CLIENT_SECRET,
        access_token=TEST_TOKEN,
        refresh_token=TEST_TOKEN,
        token=EXPIRED,
    )
    stub_invalid_grant_on_refresh(seeded_wiremock)

    result = cli_runner("-o", "json", "portfolios", "list")

    assert (
        result.returncode == 11
    ), f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    stderr = " ".join(result.stderr.split())
    assert "Session Expired" in stderr
    assert "sbplus auth logout" in stderr
    assert "sbplus auth login" in stderr
