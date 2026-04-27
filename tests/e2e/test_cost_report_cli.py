"""CLI E2E tests for the cost-report command group.

Covers:
- ``sbplus -o json cost-report estimate --portfolio <id> --exante-request-id <eid>``
  → exit 0 and JSON containing cost-report order data
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable

import pytest

from tests.e2e._stubs import _EXANTE_REQUEST_ID, _PORTFOLIO_ID, stub_cost_report

CliRunner = Callable[..., subprocess.CompletedProcess[str]]


@pytest.mark.e2e
def test_cost_report_estimate_json(cli_runner: CliRunner, seeded_wiremock: str) -> None:
    """``sbplus -o json cost-report estimate`` returns cost report matching stub."""
    stub_cost_report(seeded_wiremock, _PORTFOLIO_ID)
    result = cli_runner(
        "-o",
        "json",
        "cost-report",
        "estimate",
        "--portfolio",
        _PORTFOLIO_ID,
        "--exante-request-id",
        _EXANTE_REQUEST_ID,
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert data["orderData"]["isin"] is not None
